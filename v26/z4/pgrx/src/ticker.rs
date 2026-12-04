//! Backend/probe-owned epoch ticker primitives.
//!
//! This module intentionally has no pgrx or PostgreSQL API dependency.  The
//! ticker thread only increments a wasmtime Engine epoch and uses Rust-owned
//! synchronization/time primitives.  It is spike infrastructure, not
//! production pgagent_wasm code.

use std::sync::atomic::{AtomicU64, Ordering};
use std::sync::{Arc, Condvar, Mutex};
use std::thread::{self, JoinHandle};
use std::time::{Duration, Instant};
use wasmtime::Engine;

pub struct TickerShared {
    stop: Mutex<bool>,
    condvar: Condvar,
    ticks: AtomicU64,
    signal_mask_rc: Mutex<Option<i32>>,
    thread_identity: Mutex<Option<String>>,
}

pub struct TickerControl {
    pub id: String,
    pub interval_ms: u64,
    pub shared: Arc<TickerShared>,
    handle: Option<JoinHandle<()>>,
    pub started_instant: Instant,
}

pub struct TickerShutdown {
    pub id: String,
    pub join_latency_ms: u128,
    pub ticks: u64,
    pub join_error: bool,
    pub signal_mask_rc: Option<i32>,
    pub thread_identity: Option<String>,
}

fn block_all_signals_at_thread_start() -> i32 {
    unsafe {
        let mut set: libc::sigset_t = std::mem::zeroed();
        libc::sigfillset(&mut set);
        libc::pthread_sigmask(libc::SIG_BLOCK, &set, std::ptr::null_mut())
    }
}

pub fn spawn_ticker(
    engine: Engine,
    interval_ms: u64,
    id: String,
    hazard_hook: Option<unsafe fn()>,
) -> TickerControl {
    let shared = Arc::new(TickerShared {
        stop: Mutex::new(false),
        condvar: Condvar::new(),
        ticks: AtomicU64::new(0),
        signal_mask_rc: Mutex::new(None),
        thread_identity: Mutex::new(None),
    });
    let thread_shared = Arc::clone(&shared);
    let interval = Duration::from_millis(interval_ms.max(1));
    let handle = thread::Builder::new()
        .name(format!("z4-epoch-ticker-{id}"))
        .spawn(move || {
            let mask_rc = block_all_signals_at_thread_start();
            *thread_shared.signal_mask_rc.lock().unwrap() = Some(mask_rc);
            *thread_shared.thread_identity.lock().unwrap() = Some(format!("{:?}", thread::current().id()));
            if let Some(hook) = hazard_hook {
                unsafe { hook() };
            }
            loop {
                let mut stopped = thread_shared.stop.lock().unwrap();
                let wait = thread_shared.condvar.wait_timeout(stopped, interval).unwrap();
                stopped = wait.0;
                if *stopped {
                    break;
                }
                drop(stopped);
                engine.increment_epoch();
                thread_shared.ticks.fetch_add(1, Ordering::SeqCst);
            }
        })
        .expect("failed to spawn z4 epoch ticker thread");
    TickerControl {
        id,
        interval_ms,
        shared,
        handle: Some(handle),
        started_instant: Instant::now(),
    }
}

impl TickerControl {
    pub fn ticks(&self) -> u64 {
        self.shared.ticks.load(Ordering::SeqCst)
    }

    pub fn signal_mask_rc(&self) -> Option<i32> {
        *self.shared.signal_mask_rc.lock().unwrap()
    }

    pub fn thread_identity(&self) -> Option<String> {
        self.shared.thread_identity.lock().unwrap().clone()
    }

    pub fn request_stop(&self) {
        *self.shared.stop.lock().unwrap() = true;
        self.shared.condvar.notify_all();
    }

    pub fn shutdown(mut self) -> TickerShutdown {
        self.request_stop();
        let started = Instant::now();
        let join_error = match self.handle.take() {
            Some(handle) => handle.join().is_err(),
            None => true,
        };
        TickerShutdown {
            id: self.id.clone(),
            join_latency_ms: started.elapsed().as_millis(),
            ticks: self.ticks(),
            join_error,
            signal_mask_rc: self.signal_mask_rc(),
            thread_identity: self.thread_identity(),
        }
    }
}
