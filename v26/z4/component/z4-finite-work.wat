;; Z4 finite-work zero-import probe component core module.
;; Spike scaffold only, not production pgwasm engine code.
;;
;; Component contract (z4-finite-work.wit):
;;   probe: func(input: list<u8>) -> list<u8>
;; Byte-level behavior:
;;   input must be exactly 8 bytes, interpreted as little-endian u64 N;
;;   output is exactly 8 bytes, little-endian u64 completed iteration count N.
;; The loop body is intentionally shared with z4-spin.wat so fuel/epoch
;; calibration and interruption probes measure the same fundamental work shape.
(module
  (memory (export "cm32p2_memory") 1)
  (global $arena_off (mut i32) (i32.const 128))

  (func $ensure_memory (param $end i32)
    (local $needed_pages i32)
    (local $current_pages i32)
    (local.set $needed_pages
      (i32.div_u (i32.add (local.get $end) (i32.const 65535)) (i32.const 65536)))
    (local.set $current_pages (memory.size))
    (if (i32.gt_u (local.get $needed_pages) (local.get $current_pages))
      (then
        (if (i32.eqz
              (i32.ne
                (memory.grow (i32.sub (local.get $needed_pages) (local.get $current_pages)))
                (i32.const -1)))
          (then (unreachable))))))

  (func $alloc (param $len i32) (param $align i32) (result i32)
    (local $cur i32)
    (local $base i32)
    (local.set $cur (global.get $arena_off))
    (local.set $base
      (i32.and
        (i32.add (local.get $cur) (i32.sub (local.get $align) (i32.const 1)))
        (i32.xor (i32.sub (local.get $align) (i32.const 1)) (i32.const -1))))
    (call $ensure_memory (i32.add (local.get $base) (local.get $len)))
    (global.set $arena_off (i32.add (local.get $base) (local.get $len)))
    (local.get $base))

  (func $copy (param $dst i32) (param $src i32) (param $len i32)
    (local $i i32)
    (block $done
      (loop $loop
        (br_if $done (i32.ge_u (local.get $i) (local.get $len)))
        (i32.store8 (i32.add (local.get $dst) (local.get $i))
                    (i32.load8_u (i32.add (local.get $src) (local.get $i))))
        (local.set $i (i32.add (local.get $i) (i32.const 1)))
        (br $loop))))

  (func (export "cm32p2_realloc")
        (param $old_ptr i32) (param $old_len i32) (param $align i32) (param $new_len i32)
        (result i32)
    (local $ptr i32)
    (if (result i32) (i32.eqz (local.get $new_len))
      (then (i32.const 0))
      (else
        (local.set $ptr (call $alloc (local.get $new_len) (local.get $align)))
        (call $copy (local.get $ptr) (local.get $old_ptr)
          (select (local.get $old_len) (local.get $new_len)
            (i32.lt_u (local.get $old_len) (local.get $new_len))))
        (local.get $ptr))))

  ;; One deterministic finite/spin work unit. The result is intentionally not
  ;; algebraically trivial and is also stored in guest memory each iteration so
  ;; the loop is visible to instruction/fuel accounting rather than a candidate
  ;; for complete compile-time erasure.
  (func $work_unit (param $acc i64) (param $n i64) (result i64)
    (local $next i64)
    (local.set $next
      (i64.rotr
        (i64.xor
          (i64.add
            (i64.mul (local.get $acc) (i64.const 6364136223846793005))
            (i64.add (local.get $n) (i64.const 1442695040888963407)))
          (i64.shr_u (local.get $acc) (i64.const 29)))
        (i64.const 17)))
    (i64.store (i32.const 32) (local.get $next))
    (local.get $next))

  (func (export "cm32p2||probe") (param $in_ptr i32) (param $in_len i32) (result i32)
    (local $iterations i64)
    (local $completed i64)
    (local $acc i64)
    (local $ret i32)
    (local $out i32)
    (if (i32.ne (local.get $in_len) (i32.const 8))
      (then (unreachable)))
    (local.set $iterations (i64.load (local.get $in_ptr)))
    (local.set $completed (i64.const 0))
    (local.set $acc (i64.const 0x6a09e667f3bcc909))
    (block $done
      (loop $loop
        (br_if $done (i64.ge_u (local.get $completed) (local.get $iterations)))
        (local.set $acc (call $work_unit (local.get $acc) (local.get $completed)))
        (local.set $completed (i64.add (local.get $completed) (i64.const 1)))
        (br $loop)))
    ;; Return list<u8> containing exactly the little-endian completed count.
    (local.set $ret (call $alloc (i32.const 8) (i32.const 4)))
    (local.set $out (call $alloc (i32.const 8) (i32.const 1)))
    (i64.store (local.get $out) (local.get $completed))
    (i32.store (local.get $ret) (local.get $out))
    (i32.store (i32.add (local.get $ret) (i32.const 4)) (i32.const 8))
    (local.get $ret))

  (func (export "cm32p2||probe_post") (param i32))
  (func (export "cm32p2_initialize"))
)
