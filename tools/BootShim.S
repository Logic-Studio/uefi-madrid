// Only QEMU virt, from 0x41800000, entered after gzip expansion.
.text
start:
  b boot
  nop
  .quad FD_BASE
length:
  .quad FD_SIZE + (_Payload - start)
  .zero 32
  .ascii "ARM\x64"
  .long 0
boot:
  mov x1, #0x40ff0000
  ldr w1, [x1]
  ldr w2, =0x4d414452
  cmp w1, w2
  b.ne stop
  // Validate the synthetic FDT slot before writing anything.
  mov x1, #0x41300000
  cmp x0, x1
  b.ne stop
  adr x1, _Payload
  ldr x7, length
  adr x6, start
  sub x6, x1, x6
  mov x3, #FD_SIZE
  add x6, x6, x3
  subs x7, x7, x6
  b.ls stop
  cmp x7, #0x100, lsl #12
  b.hi stop
  tst x7, #4095
  b.ne stop
  mov x2, #FD_BASE
  mov x3, #FD_SIZE
  bl copy
  mov x2, #0x41600000
  mov x3, x7
  bl copy
  ldr x2, =0xa70ff000
  ldr x3, =0x314b44524e584e55
  mov x4, #0x41600000
  stp x3, x4, [x2]
  str x7, [x2, #16]
  dsb sy
  ic iallu
  dsb sy
  isb
  mov x2, #FD_BASE
  br x2
copy:
  ldp x4, x5, [x1], #16
  stp x4, x5, [x2], #16
  subs x3, x3, #16
  b.ne copy
  ret
stop:
  wfe
  b stop
  .ltorg
  .balign 16
_Payload:
