//! Bounded outer polling for the qualification executor. A host completion
//! occupies one waiting slot; an engine wake merely authorizes another poll.
//! Neither waker retains PostgreSQL state.

use std::future::{Future, poll_fn};
#[cfg(test)]
use std::pin::pin;
use std::sync::{Arc, Mutex, atomic::{AtomicBool, Ordering}};
use std::task::{Context, Poll, Wake, Waker};
use std::time::{Duration, Instant};

const POLL_LIMIT: usize = 4096;
const TURN_LIMIT: Duration = Duration::from_secs(2);

#[derive(Debug)]
pub(crate) enum Request {
    Yield,
    Query(Vec<u8>),
    ChildInvoke { handle: u64, op: u32, payload: Vec<u8>, fuel_slice: u64 },
}

#[derive(Debug)]
enum Status {
    Queued(Request),
    InService,
    Completed(Vec<u8>),
}

#[derive(Debug)]
struct Slot {
    ticket: u64,
    waker: Waker,
    status: Status,
}

#[derive(Debug, Default)]
struct Shared {
    slot: Option<Slot>,
    seq: u64,
}

#[derive(Debug, Clone, Default)]
pub(crate) struct Suspend(Arc<Mutex<Shared>>);

struct Ticket<'a>(&'a Suspend, u64);

impl Drop for Ticket<'_> {
    fn drop(&mut self) {
        if let Ok(mut state) = self.0.0.lock() {
            if state.slot.as_ref().is_some_and(|slot| slot.ticket == self.1) {
                state.slot = None;
            }
        }
    }
}

impl Suspend {
    fn take_request(&self) -> Result<Option<(u64, Request)>, &'static str> {
        let mut state = self.0.lock().map_err(|_| "driver_state")?;
        let Some(slot) = state.slot.as_mut() else { return Ok(None) };
        if !matches!(slot.status, Status::Queued(_)) {
            return Err("request_not_queued");
        }
        let Status::Queued(request) = std::mem::replace(&mut slot.status, Status::InService) else {
            unreachable!()
        };
        Ok(Some((slot.ticket, request)))
    }

    pub(crate) fn complete(&self, ticket: u64, bytes: Vec<u8>) -> Result<(), &'static str> {
        let waker = {
            let mut state = self.0.lock().map_err(|_| "driver_state")?;
            let Some(slot) = state.slot.as_mut() else { return Err("request_not_in_service") };
            if slot.ticket != ticket || !matches!(slot.status, Status::InService) {
                return Err("request_not_in_service");
            }
            slot.status = Status::Completed(bytes);
            slot.waker.clone()
        };
        waker.wake();
        Ok(())
    }
}

pub(crate) async fn suspend_for(suspend: &Suspend, request: Request) -> Result<Vec<u8>, &'static str> {
    let mut first = Some(request);
    let mut ticket: Option<Ticket<'_>> = None;
    poll_fn(|cx| {
        let mut state = suspend.0.lock().map_err(|_| "driver_state")?;
        if let Some(ticket) = &ticket {
            let Some(slot) = state.slot.as_mut().filter(|slot| slot.ticket == ticket.1) else {
                return Poll::Ready(Err("request_absent"));
            };
            if matches!(slot.status, Status::Completed(_)) {
                let Some(Slot { status: Status::Completed(bytes), .. }) = state.slot.take() else {
                    unreachable!()
                };
                return Poll::Ready(Ok(bytes));
            }
            slot.waker.clone_from(cx.waker());
            return Poll::Pending;
        }
        if state.slot.is_some() {
            return Poll::Ready(Err("request_slot_busy"));
        }
        let id = state.seq.checked_add(1).ok_or("request_id_limit")?;
        let request = first.take().ok_or("request_absent")?;
        state.seq = id;
        state.slot = Some(Slot { ticket: id, waker: cx.waker().clone(), status: Status::Queued(request) });
        ticket = Some(Ticket(suspend, id));
        Poll::Pending
    }).await
}

#[derive(Default)]
struct Notify(AtomicBool);

impl Wake for Notify {
    fn wake(self: Arc<Self>) { self.wake_by_ref(); }
    fn wake_by_ref(self: &Arc<Self>) { self.0.store(true, Ordering::Release); }
}

pub(crate) enum Turn<T> {
    Ready(T),
    Retry,
    Service(u64, Request),
}

pub(crate) struct Driver {
    suspend: Suspend,
    deadline: Instant,
    polls_left: usize,
    notify: Arc<Notify>,
}

impl Driver {
    pub(crate) fn new(suspend: Suspend) -> Self {
        Self { suspend, deadline: Instant::now() + TURN_LIMIT, polls_left: POLL_LIMIT, notify: Arc::new(Notify::default()) }
    }

    /// Advance the frame by exactly one outer poll. No PG calls are possible.
    pub(crate) fn poll<F: Future + ?Sized>(
        &mut self, mut future: std::pin::Pin<&mut F>,
    ) -> Result<Turn<F::Output>, &'static str> {
        if Instant::now() >= self.deadline { return Err("driver_deadline"); }
        self.polls_left = self.polls_left.checked_sub(1).ok_or("driver_poll_bound")?;
        self.notify.0.store(false, Ordering::Release);
        let waker = Waker::from(Arc::clone(&self.notify));
        let result = future.as_mut().poll(&mut Context::from_waker(&waker));
        if Instant::now() >= self.deadline { return Err("driver_deadline"); }
        if let Poll::Ready(value) = result { return Ok(Turn::Ready(value)); }
        if let Some((id, request)) = self.suspend.take_request()? { return Ok(Turn::Service(id, request)); }
        if self.notify.0.load(Ordering::Acquire) { Ok(Turn::Retry) } else { Err("driver_no_wake") }
    }

    #[cfg(test)]
    pub(crate) fn run<F: Future>(&mut self, future: F) -> Result<F::Output, &'static str> {
        self.run_probe(future, || {})
    }

    #[cfg(test)]
    pub(crate) fn run_epoch_probe<F: Future>(
        &mut self, future: F, engine: &wasmtime::Engine,
    ) -> Result<F::Output, &'static str> {
        self.run_probe(future, || engine.increment_epoch())
    }

    #[cfg(test)]
    fn run_probe<F: Future>(&mut self, future: F, mut on_yield: impl FnMut()) -> Result<F::Output, &'static str> {
        let mut future = pin!(future);
        loop {
            match self.poll(future.as_mut())? {
                Turn::Ready(value) => return Ok(value),
                Turn::Retry => (),
                Turn::Service(id, Request::Yield) => {
                    on_yield();
                    self.suspend.complete(id, Vec::new())?;
                }
                Turn::Service(_, Request::Query(_)) => return Err("pg_query_unavailable_in_rust_probe"),
                Turn::Service(_, Request::ChildInvoke { .. }) => return Err("pg_child_unavailable_in_rust_probe"),
            }
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::cell::Cell;

    #[test]
    fn refuses_pending_without_a_wake_after_one_poll() {
        let polls = Cell::new(0);
        let mut driver = Driver::new(Suspend::default());
        let result = driver.run(poll_fn(|_| {
            polls.set(polls.get() + 1);
            Poll::<()>::Pending
        }));
        assert_eq!(result, Err("driver_no_wake"));
        assert_eq!(polls.get(), 1);
    }

    #[test]
    fn engine_wake_is_not_a_completion() {
        let suspend = Suspend::default();
        let mut driver = Driver::new(suspend.clone());
        let first = Cell::new(true);
        assert_eq!(driver.run(poll_fn(|cx| {
            if first.replace(false) {
                cx.waker().wake_by_ref();
                Poll::Pending
            } else {
                Poll::Ready(())
            }
        })), Ok(()));
        assert_eq!(suspend.0.lock().unwrap().seq, 0);
        assert_eq!(driver.run(suspend_for(&suspend, Request::Yield)), Ok(Ok(Vec::new())));
        assert_eq!(suspend.0.lock().unwrap().seq, 1);
        assert_eq!(driver.polls_left, POLL_LIMIT - 4);
    }

    #[test]
    fn query_requires_the_exact_outer_completion_and_cleans_its_slot() {
        let suspend = Suspend::default();
        let mut driver = Driver::new(suspend.clone());
        let mut future = Box::pin(suspend_for(&suspend, Request::Query(vec![1])));
        let Turn::Service(id, Request::Query(request)) = driver.poll(future.as_mut()).unwrap() else {
            panic!("query must be passed to the outer driver");
        };
        assert!(request == [1]);
        assert_eq!(suspend.complete(id + 1, Vec::new()), Err("request_not_in_service"));
        assert_eq!(suspend.complete(id, vec![2]), Ok(()));
        assert_eq!(suspend.complete(id, Vec::new()), Err("request_not_in_service"));
        assert!(matches!(driver.poll(future.as_mut()), Ok(Turn::Ready(Ok(bytes))) if bytes == [2]));
        assert!(suspend.0.lock().unwrap().slot.is_none());
    }

    #[test]
    fn poll_budget_covers_all_calls() {
        let mut driver = Driver::new(Suspend::default());
        driver.polls_left = 1;
        assert_eq!(driver.run(std::future::ready(1)), Ok(1));
        assert_eq!(driver.run(std::future::ready(2)), Err("driver_poll_bound"));
    }
}
