;; v26 W3 test-only host-boundary probe core module.
;; Spike scaffold only; not production pgwasm engine code.
;;
;; Component-level contract (w3-host-boundary.wit):
;;   import trigger-error: func()
;;   export step: func(input: list<u8>) -> list<u8>
;; Behavior:
;;   step calls trigger-error before any echo behavior. If the host function
;;   returns normally, output bytes are exactly the input bytes. If the host
;;   function raises or traps, this probe produces no output.
;;
;; The single world-level import is the frozen W3 test-only boundary. It is not
;; a production host import, capability, resource, or handle surface.

(module
  ;; Standard cm32p2 encoding of the world-level WIT import
  ;; `trigger-error: func()`.
  (import "" "trigger-error" (func $trigger_error))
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

  (func (export "cm32p2||step") (param $in_ptr i32) (param $in_len i32) (result i32)
    (local $ret i32)
    (local $out i32)
    ;; The test-only boundary is deliberately first. Lane B decides, from the
    ;; strict fault_spec parameters, whether this import returns normally,
    ;; exercises a protected PG_ERROR boundary, or performs bounded host SQL.
    (call $trigger_error)
    (local.set $ret (call $alloc (i32.const 8) (i32.const 4)))
    (local.set $out (call $alloc (local.get $in_len) (i32.const 1)))
    (call $copy (local.get $out) (local.get $in_ptr) (local.get $in_len))
    (i32.store (local.get $ret) (local.get $out))
    (i32.store (i32.add (local.get $ret) (i32.const 4)) (local.get $in_len))
    (local.get $ret))

  (func (export "cm32p2||step_post") (param i32))
  (func (export "cm32p2_initialize"))
)
