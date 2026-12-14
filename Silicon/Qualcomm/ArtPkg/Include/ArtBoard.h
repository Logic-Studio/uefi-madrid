#ifndef ART_BOARD_H_
#define ART_BOARD_H_

// Private platform metadata. These addresses are never dereferenced on virt.
#define ART_BOARD_VERSION  2

typedef struct {
  UINT64 Start;
  UINT64 EndExclusive;
} ART_EXCLUSION;

typedef struct {
  UINT32        Version;
  UINT32        TimerHz;
  UINT64        GicD;
  UINT64        GicR;
  UINT64        Mpidr[8];
  UINT32        Width;
  UINT32        Height;
  UINT32        RearWidth;
  UINT32        RearHeight;
  UINT64        Unresolved;
  ART_EXCLUSION Fixed[64];
  ART_EXCLUSION AndroidRam[20]; // Observations only, never EFI resource HOBs.
  UINT32        SocId;
  UINT32        GpuId;
  UINT32        Stride;
  UINT32        RearStride;
  UINT32        Midr[8];
} ART_BOARD_INFO;

#define MADRID_LAB_DTB  0x41300000ULL
extern EFI_GUID gArtBoardInfoGuid;
extern EFI_GUID gMadridEntryArgGuid;
#endif
