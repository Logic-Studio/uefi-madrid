#include <Uefi.h>
#include <Library/SerialPortLib.h>
#include <Library/BaseLib.h>

EFI_STATUS EFIAPI MadridEntry (EFI_HANDLE Image, EFI_SYSTEM_TABLE *Table)
{
  STATIC UINT8 Message[] = "MADRID:DXE\n";
  SerialPortWrite (Message, sizeof (Message) - 1);
  CpuDeadLoop ();
  return EFI_SUCCESS;
}
