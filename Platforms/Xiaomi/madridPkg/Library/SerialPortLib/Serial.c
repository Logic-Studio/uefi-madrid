#include <Base.h>
#include <EarlyLog.h>
#include <Library/SerialPortLib.h>

// The only MMIO output is the QEMU virt PL011.
RETURN_STATUS EFIAPI SerialPortInitialize (VOID) { return RETURN_SUCCESS; }

UINTN EFIAPI SerialPortWrite (UINT8 *Buffer, UINTN Length)
{
  volatile UINT32 *Data = (volatile UINT32 *)(UINTN)0x09000000;
  for (UINTN Index = 0; Index < Length; Index++) {
    AppendByte (EARLY_LOG, Buffer[Index]);
    *Data = Buffer[Index];
  }
  return Length;
}

UINTN EFIAPI SerialPortRead (UINT8 *Buffer, UINTN Length) { return 0; }
BOOLEAN EFIAPI SerialPortPoll (VOID) { return FALSE; }
