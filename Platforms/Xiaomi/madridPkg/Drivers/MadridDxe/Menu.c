// QEMU virt only. Supply the upstream application with PL011 keys and RAM GOP.
#include <Uefi.h>
#include <PiDxe.h>
#include <Library/BaseLib.h>
#include <Library/DxeServicesLib.h>
#include <Library/MemoryAllocationLib.h>
#include <Library/SerialPortLib.h>
#include <Library/UefiBootServicesTableLib.h>
#include <Protocol/DevicePath.h>
#include <Protocol/SerialIo.h>
#include <Protocol/UniXNUMenuPlugin.h>

STATIC BOOLEAN Waiting;
STATIC BOOLEAN XnuVolume;
STATIC EFI_SIMPLE_TEXT_OUTPUT_PROTOCOL LabOutput;

// Route DarwinBoot Print() diagnostics to the same diskless PL011 session.
STATIC EFI_STATUS EFIAPI
PrintLine (EFI_SIMPLE_TEXT_OUTPUT_PROTOCOL *This, CHAR16 *Line)
{
  while (*Line != 0) {
    UINT8 Byte = (UINT8)*Line++;
    SerialPortWrite (&Byte, 1);
  }
  return EFI_SUCCESS;
}

STATIC EFI_SIMPLE_TEXT_INPUT_PROTOCOL Input;
STATIC EFI_SERIAL_IO_PROTOCOL Serial;
STATIC struct {
  VENDOR_DEVICE_PATH Vendor;
  EFI_DEVICE_PATH_PROTOCOL End;
} InputPath = {
  { { HARDWARE_DEVICE_PATH, HW_VENDOR_DP, { sizeof (VENDOR_DEVICE_PATH), 0 } },
    { 0xd4512801, 0xa29c, 0x4572, { 0xbf, 0x91, 0xfa, 0x82, 0xab, 0x44, 0x21, 0x25 } } },
  { END_DEVICE_PATH_TYPE, END_ENTIRE_DEVICE_PATH_SUBTYPE, { 4, 0 } }
};

STATIC EFI_STATUS EFIAPI
WriteLog (EFI_SERIAL_IO_PROTOCOL *This, UINTN *Size, VOID *Buffer)
{
  *Size = SerialPortWrite (Buffer, *Size);
  return EFI_SUCCESS;
}

STATIC BOOLEAN
Ready (VOID)
{
  return (*(volatile UINT32 *)(UINTN)0x09000018 & BIT4) == 0;
}

STATIC VOID EFIAPI
Notify (EFI_EVENT Event, VOID *Context)
{
  if (!Waiting) {
    STATIC UINT8 Marker[] = "MADRID:KEY\n";
    SerialPortWrite (Marker, sizeof (Marker) - 1);
    Waiting = TRUE;
  }
  if (Ready ()) {
    gBS->SignalEvent (Event);
  }
}

STATIC EFI_STATUS EFIAPI
ResetInput (EFI_SIMPLE_TEXT_INPUT_PROTOCOL *This, BOOLEAN Extended)
{
  return EFI_SUCCESS;
}

STATIC EFI_STATUS EFIAPI
ReadKey (EFI_SIMPLE_TEXT_INPUT_PROTOCOL *This, EFI_INPUT_KEY *Key)
{
  if (!Ready ()) {
    return EFI_NOT_READY;
  }
  Waiting = FALSE;
  Key->ScanCode = 0;
  Key->UnicodeChar = *(volatile UINT32 *)(UINTN)0x09000000 & 0xff;
  return EFI_SUCCESS;
}

STATIC EFI_STATUS EFIAPI
Diagnostics (UNIXNU_MENU_PLUGIN_PROTOCOL *This, EFI_GRAPHICS_OUTPUT_PROTOCOL *Gop,
             CONST UNIXNU_PLUGIN_RECT *Content, UNIXNU_MENU_PLUGIN_DRAW_STATUS Status)
{
  EFI_INPUT_KEY Key;
  UINTN Index;
  STATIC UINT8 Line[] = "MADRID:TOOL PRIMARY OK\n";
  if (Gop->Mode->Info->HorizontalResolution != 1208 ||
      Gop->Mode->Info->VerticalResolution != 2624 ||
      Gop->Mode->Info->PixelsPerScanLine != 1216) {
    return EFI_DEVICE_ERROR;
  }
  Status (This, 0, L"Madrid / QEMU   1208 x 2624");
  Status (This, 1, XnuVolume ? L"FAT32  128 MiB  read only" : L"FAT12   1 MiB   read only");
  Status (This, 2, L"Press any key to return");
  SerialPortWrite (Line, sizeof (Line) - 1);
  if (EFI_ERROR (gBS->WaitForEvent (1, &Input.WaitForKey, &Index))) {
    return EFI_DEVICE_ERROR;
  }
  return ReadKey (&Input, &Key);
}

STATIC UNIXNU_MENU_PLUGIN_PROTOCOL Tool = {
  UNIXNU_MENU_PLUGIN_PROTOCOL_SIGNATURE, UNIXNU_MENU_PLUGIN_PROTOCOL_VERSION,
  L"Madrid diagnostics", Diagnostics
};

EFI_STATUS StartMenu (EFI_HANDLE Image, EFI_HANDLE Display, BOOLEAN Xnu);

EFI_STATUS
StartMenu (EFI_HANDLE Image, EFI_HANDLE Display, BOOLEAN Xnu)
{
  STATIC CONST EFI_GUID App = {
    0x9b665204, 0xa133, 0x47a2, { 0x93, 0x96, 0x9e, 0x2b, 0x37, 0x0a, 0x4e, 0x25 }
  };
  EFI_HANDLE Console = NULL;
  EFI_HANDLE Child;
  VOID *Data;
  UINTN Size;
  EFI_STATUS Result;

  XnuVolume = Xnu;
  Input.ReadKeyStroke = ReadKey;
  Input.Reset = ResetInput;
  Serial.Revision = EFI_SERIAL_IO_PROTOCOL_REVISION;
  Serial.Write = WriteLog;
  if (EFI_ERROR (gBS->CreateEvent (EVT_NOTIFY_WAIT, TPL_NOTIFY, Notify, NULL, &Input.WaitForKey)) ||
      EFI_ERROR (gBS->InstallMultipleProtocolInterfaces (
        &Console, &gEfiDevicePathProtocolGuid, &InputPath,
        &gEfiSimpleTextInProtocolGuid, &Input, &gEfiSerialIoProtocolGuid, &Serial,
        &gUniXNUMenuPluginProtocolGuid, &Tool, NULL))) {
    return EFI_DEVICE_ERROR;
  }

  gST->ConsoleInHandle = Console;
  gST->ConIn = &Input;
  LabOutput.OutputString = PrintLine;
  gST->ConOut = &LabOutput;
  gST->ConsoleOutHandle = Display;
  gST->Hdr.CRC32 = 0;
  gST->Hdr.CRC32 = CalculateCrc32 (gST, gST->Hdr.HeaderSize);
  Result = GetSectionFromAnyFv (&App, EFI_SECTION_PE32, 0, &Data, &Size);
  if (EFI_ERROR (Result)) {
    return Result;
  }
  Result = gBS->LoadImage (FALSE, Image, NULL, Data, Size, &Child);
  FreePool (Data);
  if (EFI_ERROR (Result)) {
    return Result;
  }
  return gBS->StartImage (Child, NULL, NULL);
}
