// Offline UEFI application. Requires an existing Boot Services environment.
#include <Uefi.h>
#include <Protocol/GraphicsOutput.h>

static EFI_GUID Graphics = EFI_GRAPHICS_OUTPUT_PROTOCOL_GUID;
static UINT64 Map[16384];
// Read by the host emulator before unloading the image. No console, variable
// services, serial I/O or physical output. A zero signature means no snapshot.
typedef struct {
  UINT64 Signature;
  UINT64 Stride;
  UINT64 Format;
  UINT64 Base;
  UINT64 Bytes;
  UINT64 LargestPages;
  UINT64 DescriptorCount;
} MADRID_OBSERVATION;

__declspec(dllexport) volatile MADRID_OBSERVATION MadridObservation;

EFI_STATUS EFIAPI
EfiMain (EFI_HANDLE Image, EFI_SYSTEM_TABLE *St)
{
  MadridObservation.Signature = 0;
  if (!Image || !St || St->Hdr.Signature != EFI_SYSTEM_TABLE_SIGNATURE ||
      St->Hdr.HeaderSize < sizeof (*St) || !St->BootServices) {
    return EFI_UNSUPPORTED;
  }
  EFI_BOOT_SERVICES *Bs = St->BootServices;
  if (Bs->Hdr.Signature != EFI_BOOT_SERVICES_SIGNATURE ||
      Bs->Hdr.HeaderSize < sizeof (*Bs) || !Bs->GetMemoryMap || !Bs->HandleProtocol || !St->ConsoleOutHandle) {
    return EFI_UNSUPPORTED;
  }

  EFI_GRAPHICS_OUTPUT_PROTOCOL *Gop = NULL;
  EFI_STATUS Status = Bs->HandleProtocol (St->ConsoleOutHandle, &Graphics, (VOID **)&Gop);
  if (EFI_ERROR (Status)) {
    return Status;
  }
  if (!Gop || !Gop->Mode || !Gop->Mode->Info ||
      Gop->Mode->Mode >= Gop->Mode->MaxMode ||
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
    // The firmware may return unsorted descriptors. Reject ambiguous intervals
    // before reporting any conventional pages, even outside the display.
    for (UINTN Other = 0; Other < Offset; Other += Step) {
      EFI_MEMORY_DESCRIPTOR *Prev = (VOID *)((UINT8 *)Map + Other);
      if (Start < Prev->PhysicalStart + (Prev->NumberOfPages << 12) &&
          Prev->PhysicalStart < Limit) {
        return EFI_COMPROMISED_DATA;
      }
    }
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

  MadridObservation.Stride = Info->PixelsPerScanLine;
  MadridObservation.Format = Info->PixelFormat;
  MadridObservation.Base = Base;
  MadridObservation.Bytes = Mode->FrameBufferSize;
  MadridObservation.LargestPages = Largest;
  MadridObservation.DescriptorCount = Size / Step;
  MadridObservation.Signature = SIGNATURE_32 ('M', 'D', '3', '8');
  return EFI_SUCCESS;
}
