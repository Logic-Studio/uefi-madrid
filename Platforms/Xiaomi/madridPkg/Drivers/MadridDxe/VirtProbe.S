#include <AsmMacroLib.h>

// EL1, virt only. No CPU_ON, reset, interrupt enables or timer programming.
ASM_FUNC (VirtProbe)
  mrs x9, cntfrq_el0
  cbz x9, 2f
  isb
  mrs x10, cntvct_el0
  mov x11, #0x4000
1:
  isb
  mrs x12, cntvct_el0
  cmp x12, x10
  b.hi 3f
  subs x11, x11, #1
  b.ne 1b
2:
  mov x0, #0
  ret
3:
  movz w0, #0x8400, lsl #16
  hvc #0
  ret

// Bounded synchronous exception self-test. Only resume our own BRK.
ASM_FUNC (VirtBreakTest)
  mrs x9, vbar_el1
  mrs x10, daif
  msr daifset, #15
  adr x11, .Lvectors
  msr vbar_el1, x11
  isb
  mov x0, #0
.Lbreak:
  brk #0x20
  msr vbar_el1, x9
  isb
  msr daif, x10
  ret

.p2align 11
.Lvectors:
.rept 16
  b .Ltrap
  .space 124
.endr
.Ltrap:
  mrs x0, esr_el1
  lsr x11, x0, #26
  cmp x11, #0x3c
  b.ne .Lstop
  mrs x11, elr_el1
  adr x12, .Lbreak
  cmp x11, x12
  b.ne .Lstop
  add x11, x11, #4
  msr elr_el1, x11
  eret
.Lstop:
  wfe
  b .Lstop
