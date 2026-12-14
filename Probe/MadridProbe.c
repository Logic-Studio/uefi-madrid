// Offline UEFI application. Requires an existing Boot Services environment.
#include <Uefi.h>
#include <Protocol/GraphicsOutput.h>

static EFI_GUID Graphics = EFI_GRAPHICS_OUTPUT_PROTOCOL_GUID;
static UINT64 Map[16384];
static CHAR16 Line[80];

static EFI_STATUS
Report (EFI_SIMPLE_TEXT_OUTPUT_PROTOCOL *Out, CONST CHAR16 *Name, UINT64 Value)
{
  UINTN I = 0;
  while (Name[I] && I < ARRAY_SIZE (Line) - 22) {
    Line[I] = Name[I];
    ++I;
  }
  Line[I++] = '=';
  Line[I++] = '0';
  Line[I++] = 'x';
  for (INTN Shift = 60; Shift >= 0; Shift -= 4) {
    Line[I++] = L"0123456789abcdef"[(Value >> Shift) & 15];
  }
  Line[I++] = '\r';
  Line[I++] = '\n';
  Line[I] = 0;
  return Out->OutputString (Out, Line);
}

EFI_STATUS EFIAPI
EfiMain (EFI_HANDLE Image, EFI_SYSTEM_TABLE *St)
{
  if (!St || St->Hdr.Signature != EFI_SYSTEM_TABLE_SIGNATURE ||
      !St->BootServices || !St->ConOut || !St->ConOut->OutputString) {
    return EFI_UNSUPPORTED;
  }
  EFI_BOOT_SERVICES *Bs = St->BootServices;
  if (Bs->Hdr.Signature != EFI_BOOT_SERVICES_SIGNATURE ||
      !Bs->GetMemoryMap || !Bs->HandleProtocol || !St->ConsoleOutHandle) {
    return EFI_UNSUPPORTED;
  }

  EFI_GRAPHICS_OUTPUT_PROTOCOL *Gop = NULL;
  EFI_STATUS Status = Bs->HandleProtocol (St->ConsoleOutHandle, &Graphics, (VOID **)&Gop);
  if (EFI_ERROR (Status)) {
    return Status;
  }
  if (!Gop || !Gop->Mode || !Gop->Mode->Info ||
      Gop->Mode->SizeOfInfo < sizeof (EFI_GRAPHICS_OUTPUT_MODE_INFORMATION)) {
    return EFI_NOT_READY;
  }
  EFI_GRAPHICS_OUTPUT_PROTOCOL_MODE *Mode = Gop->Mode;
  EFI_GRAPHICS_OUTPUT_MODE_INFORMATION *Info = Mode->Info;
  if (Info->HorizontalResolution != 1208 || Info->VerticalResolution != 2624 ||
      (Info->PixelFormat != PixelRedGreenBlueReserved8BitPerColor &&
       Info->PixelFormat != PixelBlueGreenRedReserved8BitPerColor) || Info->PixelsPerScanLine < 1208 ||
      (Mode->FrameBufferBase & 3) || Mode->FrameBufferBase < 0xF8C60000ULL ||
      Mode->FrameBufferBase >= 0xFB760000ULL ||
      Mode->FrameBufferSize < (UINT64)Info->PixelsPerScanLine * 2624 * 4 ||
      Mode->FrameBufferSize > 0xFB760000ULL - Mode->FrameBufferBase) {
    return EFI_UNSUPPORTED;
  }

  UINTN Size = sizeof Map, Key, Step;
  UINT32 Version;
  Status = Bs->GetMemoryMap (&Size, (EFI_MEMORY_DESCRIPTOR *)Map, &Key, &Step, &Version);
  if (EFI_ERROR (Status)) {
    return Status;
  }
  if (Version != EFI_MEMORY_DESCRIPTOR_VERSION || Size > sizeof Map || !Size ||
      Step < sizeof (EFI_MEMORY_DESCRIPTOR) || Step % 8 || Size % Step) {
    return EFI_COMPROMISED_DATA;
  }
  // Check the inherited mode against the firmware map without touching pixels.
  UINT64 Largest = 0;
  UINTN Coverage = 0;
  UINT64 Base = Mode->FrameBufferBase;
  UINT64 End = Base + Mode->FrameBufferSize;
  for (UINTN Offset = 0; Offset < Size; Offset += Step) {
    EFI_MEMORY_DESCRIPTOR *D = (VOID *)((UINT8 *)Map + Offset);
    UINT64 Start = D->PhysicalStart;
    if ((Start & 4095) || !D->NumberOfPages ||
        (D->NumberOfPages > ((MAX_UINT64 - Start) >> 12))) {
      return EFI_COMPROMISED_DATA;
    }
    UINT64 Limit = Start + (D->NumberOfPages << 12);
    if (Base < Limit && Start < End) {
      if (Start > Base || Limit < End || (D->Attribute & EFI_MEMORY_RUNTIME) ||
          (D->Type != EfiReservedMemoryType && D->Type != EfiMemoryMappedIO)) {
        return EFI_UNSUPPORTED;
      }
      ++Coverage;
    }
    if (D->Type == EfiConventionalMemory && !(D->Attribute & EFI_MEMORY_RUNTIME) &&
        D->NumberOfPages > Largest) {
      Largest = D->NumberOfPages;
    }
  }
  if (Coverage != 1) {
    return EFI_UNSUPPORTED;
  }
  if (!Largest) {
    return EFI_NOT_FOUND;
  }

  EFI_SIMPLE_TEXT_OUTPUT_PROTOCOL *Out = St->ConOut;
  static CONST CHAR16 *CONST Names[] = {
    L"Madrid 0.2.5 LAB 1208x2624 stride pixels", L"GOP format", L"GOP base",
    L"GOP bytes", L"Largest conventional pages"
  };
  UINT64 Values[] = {
    Info->PixelsPerScanLine, Info->PixelFormat, Mode->FrameBufferBase,
    Mode->FrameBufferSize, Largest
  };
  for (UINTN I = 0; I < ARRAY_SIZE (Names); ++I) {
    Status = Report (Out, Names[I], Values[I]);
    if (EFI_ERROR (Status)) {
      return Status;
    }
  }
  return EFI_SUCCESS;
}
