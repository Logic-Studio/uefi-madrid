#include <AsmMacroLib.h>

// This lab entry accepts only the emulated Cortex-A72 and a runner cookie.
// No access to a memory address until the MIDR and exception level match.
ASM_FUNC (PlatformAssemblyInitialize)
  mrs x0, midr_el1
  lsr x0, x0, #4
  movz x1, #0xfd08
  movk x1, #0x0410, lsl #16
  cmp x0, x1
  b.ne 1f
  mrs x0, CurrentEL
  cmp x0, #4
  b.ne 1f
  movz x0, #0x40ff, lsl #16
  ldr w0, [x0]
  movz w1, #0x4452
  movk w1, #0x4d41, lsl #16
  cmp w0, w1
  b.ne 1f
  ret
1:
  wfe
  b 1b
