;; v26 W2 zero-import state probe, handwritten full component.
;; Spike scaffold only; not production pgwasm engine code.
;;
;; External component contract:
;;   zero imports
;;   exactly one export: step: func(input: list<u8>) -> list<u8>
;;
;; Spike-local input contract:
;;   input[0] = 0x01, input[1..8] = marker8
;; Output is exactly 66 bytes; see probe-contract.json for the immutable layout.
;;
;; The handle category uses a genuine component-model resource whose type and
;; canonical intrinsics are internal to this component.  The core module keeps
;; only the resource table index in a global as bookkeeping; the measured tag
;; is read back from the instance-private resource table entry with resource.rep.

(component
  (core module $main
    ;; These three imports are not component/host imports.  They are satisfied
    ;; below by canonical resource intrinsics for the component-local type
    ;; $w2_handle_resource before $main is instantiated.
    (import "w2:probe/internal-handle-intrinsics" "[resource-new]w2-handle"
      (func $handle_new (param i32) (result i32)))
    (import "w2:probe/internal-handle-intrinsics" "[resource-rep]w2-handle"
      (func $handle_rep (param i32) (result i32)))
    (import "w2:probe/internal-handle-intrinsics" "[resource-drop]w2-handle"
      (func $handle_drop (param i32)))

    (memory (export "cm32p2_memory") 1)
    (table $state_table 1 funcref)
    (type $tag_fn_type (func (result i32)))

    ;; Byte offset 0 starts with the fixed memory initial value W2INIT00.
    ;; The canonical-ABI bump arena starts at 128 so host-lifted input bytes
    ;; cannot overwrite the probed initial bytes.
    (global $arena_off (mut i32) (i32.const 128))
    (global $probe_global (mut i32) (i32.const 0))
    ;; -1 is the internal no-handle sentinel.  Zero is a valid resource-table
    ;; index and therefore must not be used as the sentinel.
    (global $handle_slot (mut i32) (i32.const -1))

    (func $tag_a (result i32)
      (i32.const 0x000000a1))
    (func $tag_b (result i32)
      (i32.const 0x000000b1))
    ;; Declare the functions as referenceable without populating the table:
    ;; slot zero remains null at instance creation.
    (elem declare func $tag_a $tag_b)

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

    ;; Return zero for a null table slot, otherwise indirectly invoke the
    ;; function reference currently in the slot.  The function returns the
    ;; probe-defined tag 0xA1 or 0xB1; no raw funcref identity is exposed.
    (func $table_tag_at (param $index i32) (result i32)
      (if (result i32)
        (ref.is_null (table.get $state_table (local.get $index)))
        (then (i32.const 0))
        (else
          (call_indirect $state_table (type $tag_fn_type) (local.get $index)))))

    (func $store32le (param $addr i32) (param $value i32)
      (i32.store (local.get $addr) (local.get $value)))

    (func (export "cm32p2||step") (param $in_ptr i32) (param $in_len i32) (result i32)
      (local $ret i32)
      (local $out i32)
      (local $marker_u32 i32)
      (local $selector i32)
      (local $tag i32)
      (local $handle_index i32)

      ;; The fixture contract is exact; malformed input is a probe misuse and traps.
      (if (i32.ne (local.get $in_len) (i32.const 9))
        (then (unreachable)))
      (if (i32.ne (i32.load8_u (local.get $in_ptr)) (i32.const 1))
        (then (unreachable)))

      (local.set $ret (call $alloc (i32.const 8) (i32.const 4)))
      (local.set $out (call $alloc (i32.const 66) (i32.const 1)))
      (local.set $marker_u32 (i32.load (i32.add (local.get $in_ptr) (i32.const 1))))
      (local.set $selector (i32.and (i32.load8_u (i32.add (local.get $in_ptr) (i32.const 1))) (i32.const 1)))

      ;; Header: magic W2P1, version 1, all four state categories present.
      (i32.store8 (local.get $out) (i32.const 0x57))                ;; W
      (i32.store8 (i32.add (local.get $out) (i32.const 1)) (i32.const 0x32)) ;; 2
      (i32.store8 (i32.add (local.get $out) (i32.const 2)) (i32.const 0x50)) ;; P
      (i32.store8 (i32.add (local.get $out) (i32.const 3)) (i32.const 0x31)) ;; 1
      (i32.store8 (i32.add (local.get $out) (i32.const 4)) (i32.const 1))
      (i32.store8 (i32.add (local.get $out) (i32.const 5)) (i32.const 0x0f))

      ;; Linear memory: initial read, marker write, readback.
      (call $copy (i32.add (local.get $out) (i32.const 6)) (i32.const 0) (i32.const 8))
      (call $copy (i32.const 0) (i32.add (local.get $in_ptr) (i32.const 1)) (i32.const 8))
      (call $copy (i32.add (local.get $out) (i32.const 14)) (i32.add (local.get $in_ptr) (i32.const 1)) (i32.const 8))
      (call $copy (i32.add (local.get $out) (i32.const 22)) (i32.const 0) (i32.const 8))

      ;; Mutable global: initial read, marker-u32 write, readback.
      (call $store32le (i32.add (local.get $out) (i32.const 30)) (global.get $probe_global))
      (global.set $probe_global (local.get $marker_u32))
      (call $store32le (i32.add (local.get $out) (i32.const 34)) (local.get $marker_u32))
      (call $store32le (i32.add (local.get $out) (i32.const 38)) (global.get $probe_global))

      ;; Mutable table: initial slot tag, write selected function reference,
      ;; then two independent tag observations after the write.
      (call $store32le (i32.add (local.get $out) (i32.const 42))
        (call $table_tag_at (i32.const 0)))
      (if (i32.eqz (local.get $selector))
        (then
          (table.set $state_table (i32.const 0) (ref.func $tag_a)))
        (else
          (table.set $state_table (i32.const 0) (ref.func $tag_b))))
      (call $store32le (i32.add (local.get $out) (i32.const 46))
        (call $table_tag_at (i32.const 0)))
      (call $store32le (i32.add (local.get $out) (i32.const 50))
        (call $table_tag_at (i32.const 0)))

      ;; Component-model resource/handle category.  The global stores only the
      ;; table index.  The measured nonzero value is the immutable representation
      ;; stored in this instance's component resource table and read through
      ;; resource.rep.  The resource is deliberately not dropped inside step:
      ;; dropping it here would destroy the cross-call reuse signal that the
      ;; known-reuse control is supposed to detect.  Fresh instances start with
      ;; an empty resource table and handle_slot=-1.
      (local.set $handle_index (global.get $handle_slot))
      (if (i32.eq (local.get $handle_index) (i32.const -1))
        (then (local.set $tag (i32.const 0)))
        (else (local.set $tag (call $handle_rep (local.get $handle_index)))))
      (call $store32le (i32.add (local.get $out) (i32.const 54)) (local.get $tag))

      (local.set $tag
        (select (i32.const 0x000000c2) (i32.const 0x000000c1) (local.get $selector)))
      (local.set $handle_index (call $handle_new (local.get $tag)))
      (global.set $handle_slot (local.get $handle_index))
      (call $store32le (i32.add (local.get $out) (i32.const 58))
        (call $handle_rep (local.get $handle_index)))
      (call $store32le (i32.add (local.get $out) (i32.const 62))
        (call $handle_rep (local.get $handle_index)))

      ;; list<u8> return flattens to two words; return a pointer to (ptr,len).
      (i32.store (local.get $ret) (local.get $out))
      (i32.store (i32.add (local.get $ret) (i32.const 4)) (i32.const 66))
      (local.get $ret))

    (func (export "cm32p2||step_post") (param i32))
    (func (export "cm32p2_initialize"))
    (data (i32.const 0) "W2INIT00")
  )

  ;; Component-local resource type and canonical intrinsics.  None of these
  ;; names appears in the component-level import/export surface.  They exist
  ;; only to satisfy $main's internal intrinsic imports before instantiation.
  (type $w2_handle_resource (resource (rep i32)))
  (core func $w2_handle_new (canon resource.new $w2_handle_resource))
  (core func $w2_handle_rep (canon resource.rep $w2_handle_resource))
  (core func $w2_handle_drop (canon resource.drop $w2_handle_resource))
  (core instance $w2_handle_intrinsics
    (export "[resource-new]w2-handle" (func $w2_handle_new))
    (export "[resource-rep]w2-handle" (func $w2_handle_rep))
    (export "[resource-drop]w2-handle" (func $w2_handle_drop))
  )

  (core instance $main
    (instantiate $main
      (with "w2:probe/internal-handle-intrinsics" (instance $w2_handle_intrinsics))
    )
  )

  ;; Keep the same initialization ordering shape as the wasm-tools-generated
  ;; cm32p2 components, even though this probe's initializer is empty.
  (core module $wit-component-fixup
    (type $init_fn (func))
    (import "main" "cm32p2_initialize" (func $cm32p2_initialize (type $init_fn)))
    (start $cm32p2_initialize)
  )
  (core instance $fixup
    (instantiate $wit-component-fixup
      (with "main" (instance $main))
    )
  )

  (type $u8_list (list u8))
  (type $step_type (func (param "input" $u8_list) (result $u8_list)))
  (alias core export $main "cm32p2_memory" (core memory $memory))
  (alias core export $main "cm32p2||step" (core func $core_step))
  (alias core export $main "cm32p2_realloc" (core func $core_realloc))
  (alias core export $main "cm32p2||step_post" (core func $core_step_post))
  (func $step
    (type $step_type)
    (canon lift (core func $core_step)
      (memory $memory)
      (realloc $core_realloc)
      (post-return $core_step_post)))
  (export "step" (func $step))
)
