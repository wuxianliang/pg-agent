(component
  (core module $main (;0;)
    (type (;0;) (func (param i32 i32 i32 i32) (result i32)))
    (type (;1;) (func (param i32 i32) (result i32)))
    (type (;2;) (func (param i32)))
    (type (;3;) (func))
    (table (;0;) 1 1 funcref)
    (memory (;0;) 258)
    (export "cm32p2_memory" (memory 0))
    (export "cm32p2_realloc" (func 0))
    (export "cm32p2||step" (func 1))
    (export "cm32p2||step_post" (func 2))
    (export "cm32p2_initialize" (func 3))
    (func (;0;) (type 0) (param i32 i32 i32 i32) (result i32)
      (local i32 i32 i32)
      block ;; label = @1
        local.get 3
        br_if 0 (;@1;)
        i32.const 0
        return
      end
      block ;; label = @1
        local.get 3
        i32.const 16777216
        i32.gt_u
        br_if 0 (;@1;)
        local.get 2
        i32.const 1
        local.get 2
        i32.const 1
        i32.gt_u
        select
        local.tee 2
        i32.popcnt
        i32.const 2
        i32.ge_u
        br_if 0 (;@1;)
        i32.const 0
        i32.load offset=65548
        local.tee 4
        i32.const 65552
        local.get 4
        select
        local.tee 4
        i32.const 0
        local.get 2
        i32.sub
        local.tee 5
        i32.gt_u
        br_if 0 (;@1;)
        local.get 2
        i32.const -1
        i32.add
        local.get 4
        i32.add
        local.get 5
        i32.and
        local.tee 5
        i32.const 65552
        i32.lt_u
        br_if 0 (;@1;)
        local.get 5
        i32.const 65552
        i32.sub
        i32.const 16777216
        local.get 3
        i32.sub
        i32.gt_u
        br_if 0 (;@1;)
        i32.const 0
        local.get 5
        local.get 3
        i32.add
        i32.store offset=65548
        block ;; label = @2
          local.get 0
          i32.eqz
          br_if 0 (;@2;)
          local.get 1
          i32.eqz
          br_if 0 (;@2;)
          local.get 1
          local.get 3
          local.get 1
          local.get 3
          i32.lt_u
          select
          local.tee 3
          i32.const 3
          i32.and
          local.set 4
          i32.const 0
          local.set 2
          block ;; label = @3
            local.get 3
            i32.const 4
            i32.lt_u
            br_if 0 (;@3;)
            local.get 3
            i32.const 33554428
            i32.and
            local.set 6
            i32.const 0
            local.set 2
            loop ;; label = @4
              local.get 5
              local.get 2
              i32.add
              local.tee 3
              local.get 0
              local.get 2
              i32.add
              local.tee 1
              i32.load8_u
              i32.store8
              local.get 3
              i32.const 1
              i32.add
              local.get 1
              i32.const 1
              i32.add
              i32.load8_u
              i32.store8
              local.get 3
              i32.const 2
              i32.add
              local.get 1
              i32.const 2
              i32.add
              i32.load8_u
              i32.store8
              local.get 3
              i32.const 3
              i32.add
              local.get 1
              i32.const 3
              i32.add
              i32.load8_u
              i32.store8
              local.get 6
              local.get 2
              i32.const 4
              i32.add
              local.tee 2
              i32.ne
              br_if 0 (;@4;)
            end
            local.get 4
            i32.eqz
            br_if 1 (;@2;)
          end
          local.get 0
          local.get 2
          i32.add
          local.set 3
          local.get 5
          local.get 2
          i32.add
          local.set 2
          loop ;; label = @3
            local.get 2
            local.get 3
            i32.load8_u
            i32.store8
            local.get 3
            i32.const 1
            i32.add
            local.set 3
            local.get 2
            i32.const 1
            i32.add
            local.set 2
            local.get 4
            i32.const -1
            i32.add
            local.tee 4
            br_if 0 (;@3;)
          end
        end
        local.get 5
        return
      end
      unreachable
    )
    (func (;1;) (type 1) (param i32 i32) (result i32)
      (local i32 i32 i32 i32 i32 i32 i32 i32 i32 i32 i32)
      block ;; label = @1
        i32.const 0
        i32.load offset=65548
        local.tee 2
        i32.const 65552
        local.get 2
        select
        local.tee 2
        i32.const -3
        i32.ge_u
        br_if 0 (;@1;)
        local.get 2
        i32.const 3
        i32.add
        i32.const -4
        i32.and
        local.tee 3
        i32.const 65552
        i32.lt_u
        br_if 0 (;@1;)
        local.get 3
        i32.const 65552
        i32.sub
        i32.const 16777205
        i32.ge_u
        br_if 0 (;@1;)
        i32.const 0
        local.get 3
        i32.const 12
        i32.add
        local.tee 2
        i32.store offset=65548
        block ;; label = @2
          block ;; label = @3
            local.get 1
            br_if 0 (;@3;)
            i32.const 11
            local.set 4
            i32.const 65536
            local.set 5
            i32.const 1
            local.set 6
            br 1 (;@2;)
          end
          local.get 1
          i32.const 16
          i32.add
          local.tee 4
          i32.const 16777217
          i32.ge_u
          br_if 1 (;@1;)
          local.get 2
          i32.const 65552
          local.get 2
          select
          local.tee 5
          i32.const 65552
          i32.lt_u
          br_if 1 (;@1;)
          local.get 5
          i32.const 65552
          i32.sub
          i32.const 16777200
          local.get 1
          i32.sub
          i32.gt_u
          br_if 1 (;@1;)
          i32.const 0
          local.set 2
          i32.const 0
          local.get 5
          local.get 4
          i32.add
          i32.store offset=65548
          local.get 5
          i32.const 3617091
          i32.store align=1
          local.get 5
          i32.const 16
          i32.add
          local.set 6
          local.get 0
          local.set 7
          local.get 1
          local.set 8
          i32.const 0
          local.set 9
          i32.const 0
          local.set 10
          i32.const 0
          local.set 11
          loop ;; label = @3
            local.get 6
            local.get 7
            i32.load8_u
            local.tee 12
            i32.const 2
            i32.add
            i32.store8
            block ;; label = @4
              block ;; label = @5
                local.get 12
                i32.const 10
                i32.ne
                br_if 0 (;@5;)
                local.get 2
                local.get 9
                local.get 2
                local.get 9
                i32.gt_u
                select
                local.set 9
                local.get 10
                local.get 2
                i32.add
                local.set 10
                local.get 11
                i32.const 1
                i32.add
                local.set 11
                i32.const 0
                local.set 2
                br 1 (;@4;)
              end
              local.get 2
              i32.const 1
              i32.add
              local.set 2
            end
            local.get 7
            i32.const 1
            i32.add
            local.set 7
            local.get 6
            i32.const 1
            i32.add
            local.set 6
            local.get 8
            i32.const -1
            i32.add
            local.tee 8
            br_if 0 (;@3;)
          end
          local.get 5
          local.get 2
          local.get 9
          local.get 2
          local.get 9
          i32.gt_u
          select
          local.get 9
          local.get 0
          local.get 1
          i32.add
          i32.const -1
          i32.add
          i32.load8_u
          i32.const 10
          i32.ne
          local.tee 7
          select
          i32.store offset=12 align=1
          local.get 5
          local.get 11
          local.get 7
          i32.add
          i32.store offset=4 align=1
          i32.const 0
          local.set 6
          local.get 5
          local.get 2
          i32.const 0
          local.get 7
          select
          local.get 10
          i32.add
          i32.store offset=8 align=1
        end
        local.get 3
        local.get 4
        i32.store offset=8
        local.get 3
        local.get 5
        i32.store offset=4
        local.get 3
        local.get 6
        i32.store
        local.get 3
        return
      end
      unreachable
    )
    (func (;2;) (type 2) (param i32))
    (func (;3;) (type 3)
      i32.const 0
      i32.const 65552
      i32.store offset=65548
    )
    (data (;0;) (i32.const 65536) "empty input\00")
    (@producers
      (processed-by "wit-component" "0.263.0")
    )
  )
  (core instance $main (;0;) (instantiate $main))
  (alias core export $main "cm32p2_memory" (core memory $memory (;0;)))
  (core module $wit-component-fixup (;1;)
    (type (;0;) (func))
    (import "main" "cm32p2_initialize" (func $cm32p2_initialize (;0;) (type 0)))
    (start $cm32p2_initialize)
    (@producers
      (processed-by "wit-component" "0.263.0")
    )
  )
  (core instance $fixup (;1;) (instantiate $wit-component-fixup
      (with "main" (instance $main))
    )
  )
  (type (;0;) (list u8))
  (type (;1;) (result 0 (error string)))
  (type (;2;) (func (param "input" 0) (result 1)))
  (alias core export $main "cm32p2||step" (core func $cm32p2||step (;0;)))
  (alias core export $main "cm32p2_realloc" (core func $cm32p2_realloc (;1;)))
  (alias core export $main "cm32p2||step_post" (core func $cm32p2||step_post (;2;)))
  (func $step (;0;) (type 2) (canon lift (core func $cm32p2||step) (memory $memory) (realloc $cm32p2_realloc) string-encoding=utf8 (post-return $cm32p2||step_post)))
  (export $"#func1 step" (@name "step") (;1;) "step" (func $step))
  (@producers
    (processed-by "wit-component" "0.263.0")
  )
)
