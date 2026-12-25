// QEMU only. No stack, firmware calls or physical devices after DarwinEnter.
.text
start:
  mov x8, #0x41700000
  adr x9, start
  stp x0, x9, [x8]
  mrs x10, CurrentEL
  mrs x11, sctlr_el1
  stp x10, x11, [x8, #16]
  dsb sy
  mov x8, #0x09000000
  adr x9, message
1:
  ldrb w10, [x9], #1
  cbz w10, 2f
  str w10, [x8]
  b 1b
2:
  wfe
  b 2b
message:
  .asciz "MADRID:ENTRY41\n"
