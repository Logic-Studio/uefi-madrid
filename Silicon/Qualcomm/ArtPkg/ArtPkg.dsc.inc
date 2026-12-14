# SM8975 description. No GIC driver dispatch in the emulator profile.
[PcdsFixedAtBuild]
  gArmTokenSpaceGuid.PcdGicDistributorBase|0x17000000
  gArmTokenSpaceGuid.PcdGicRedistributorsBase|0x17080000

[LibraryClasses]
  PlatformSecLib|ArtPkg/Library/PlatformSecLib/PlatformSecLib.inf
