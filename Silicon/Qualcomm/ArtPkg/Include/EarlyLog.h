#ifndef MADRID_EARLY_LOG_H
#define MADRID_EARLY_LOG_H

// Single vCPU, zeroed by the virt loader. Separate from the Android RAM table.
typedef struct {
  UINT32 Cursor;
  UINT8 Bytes[1024];
} MADRID_LOG;

#define EARLY_LOG ((volatile MADRID_LOG *)(UINTN)0x41400000)

STATIC inline VOID
AppendByte (volatile MADRID_LOG *Ring, UINT8 Value)
{
  UINT32 Pos = Ring->Cursor;
  Ring->Bytes[Pos % sizeof (Ring->Bytes)] = Value;
  Ring->Cursor = Pos + 1;
}
#endif
