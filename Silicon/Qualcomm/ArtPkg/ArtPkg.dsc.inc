# QEMU virt only. SM8975 register descriptions stay in the board HOB.
[PcdsFixedAtBuild]
  gArmTokenSpaceGuid.PcdGicDistributorBase|0x08000000
  gArmTokenSpaceGuid.PcdGicRedistributorsBase|0x080a0000

[LibraryClasses]
  PlatformSecLib|ArtPkg/Library/PlatformSecLib/PlatformSecLib.inf
