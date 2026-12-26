//! Real allocator observations: no product cap, no simulated Python recursion.
//! Run this binary alone with --test-threads=1; outer owner records time/RSS/exit.
use pg_agent_pump::canonical::{PythonPolicy, PythonValue};
use std::alloc::{GlobalAlloc, Layout, System};
use std::sync::atomic::{AtomicUsize, Ordering};
use std::time::Instant;

struct Measured;
static LIVE: AtomicUsize = AtomicUsize::new(0);
static PEAK: AtomicUsize = AtomicUsize::new(0);
unsafe impl GlobalAlloc for Measured {
    unsafe fn alloc(&self, layout: Layout) -> *mut u8 {
        let pointer = unsafe { System.alloc(layout) };
        if !pointer.is_null() {
            let live = LIVE.fetch_add(layout.size(), Ordering::SeqCst) + layout.size();
            PEAK.fetch_max(live, Ordering::SeqCst);
        }
        pointer
    }
    unsafe fn dealloc(&self, pointer: *mut u8, layout: Layout) {
        unsafe { System.dealloc(pointer, layout) };
        LIVE.fetch_sub(layout.size(), Ordering::SeqCst);
    }
}
#[global_allocator]
static ALLOCATOR: Measured = Measured;

#[test]
fn b1_full_arena_clone_deep_and_duplicate_key_space() {
    for depth in [64, 512, 1200] {
        let raw = format!("{}0{}", "[".repeat(depth), "]".repeat(depth));
        let policy = PythonPolicy::checked(4300, None).unwrap();
        let parent = PythonValue::parse(raw.as_bytes(), policy).unwrap();
        let before = LIVE.load(Ordering::SeqCst);
        PEAK.store(before, Ordering::SeqCst);
        let started = Instant::now();
        let clone = parent.subtree(parent.view()).unwrap();
        let retained = LIVE.load(Ordering::SeqCst) - before;
        assert!(retained > 0);
        assert_eq!(clone.canonical_bytes().unwrap(), raw.as_bytes());
        drop(clone);
        println!(
            "B1_RESOURCE depth={depth} retained={retained} peak={} elapsed_ns={} live_after={}",
            PEAK.load(Ordering::SeqCst),
            started.elapsed().as_nanos(),
            LIVE.load(Ordering::SeqCst)
        );
    }
    for duplicates in [1, 64, 256] {
        let large = PythonValue::from_text(vec![97; 8192]).unwrap();
        let before = LIVE.load(Ordering::SeqCst);
        PEAK.store(before, Ordering::SeqCst);
        let started = Instant::now();
        let values = (0..duplicates)
            .map(|_| (vec![107], large.clone()))
            .collect();
        let input_live = LIVE.load(Ordering::SeqCst);
        let object = PythonValue::object(values).unwrap();
        assert_eq!(object.object_len(), Some(1));
        let retained = LIVE.load(Ordering::SeqCst);
        // Cloning a selected scalar still copies the whole arena, including overwritten values.
        let scalar = object.subtree(object.view().member("k").unwrap()).unwrap();
        let clone_bytes = LIVE.load(Ordering::SeqCst) as i128 - retained as i128;
        assert!(clone_bytes >= (duplicates * 8192 * std::mem::size_of::<u32>()) as i128);
        drop(object);
        assert_eq!(scalar.view().codepoints().unwrap().len(), 8192);
        drop(scalar);
        let net_input_delta = retained as i128 - input_live as i128;
        let object_live = retained;
        let retained = retained as i128 - before as i128;
        println!(
            "B1_RESOURCE duplicates={duplicates} baseline={before} input_live={input_live} object_live={object_live} net_input_delta={net_input_delta} retained={retained} clone_bytes={clone_bytes} peak={} elapsed_ns={} live_after={}",
            PEAK.load(Ordering::SeqCst),
            started.elapsed().as_nanos(),
            LIVE.load(Ordering::SeqCst)
        );
    }
    // Exercise the actual flat direct graph -> H/J paths, separately from
    // the required whole-arena subtree clone observations above.
    for domain in ["H", "J"] {
        for depth in [64, 512, 1200] {
            use pg_agent_pump::schema::{Node, Value};
            let mut nodes = vec![Node::Number("0".to_owned())];
            for index in 0..depth {
                nodes.push(Node::List(vec![index]));
            }
            let value = Value::from_nodes(nodes, depth).unwrap();
            let expected = format!("{}0{}", "[".repeat(depth), "]".repeat(depth));
            let before = LIVE.load(Ordering::SeqCst);
            PEAK.store(before, Ordering::SeqCst);
            let started = Instant::now();
            let bytes = if domain == "H" {
                value.legacy_pg_bytes().unwrap()
            } else {
                value.view().j_bytes().unwrap()
            };
            let retained = LIVE.load(Ordering::SeqCst) as i128 - before as i128;
            let peak_delta = PEAK.load(Ordering::SeqCst) as i128 - before as i128;
            let elapsed_ns = started.elapsed().as_nanos();
            assert_eq!(bytes, expected.as_bytes());
            println!(
                "B1_DIRECT domain={domain} depth={depth} input_nodes={} retained={retained} peak_delta={peak_delta} elapsed_ns={elapsed_ns} bytes={}",
                depth + 1,
                bytes.len()
            );
        }
    }
}
