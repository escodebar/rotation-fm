# nix flake check: the share, for real. A Samba with the smb.conf and the
# password script the module makes (moved to an unprivileged port and a
# temporary folder: the build runs as nobody special), and smbclient as the
# Mac would be.
{
  lib,
  runCommand,
  nixosSystem,
  modules,
  samba,
  util-linux,
}: let
  machine = allow:
    (nixosSystem {
      system = "x86_64-linux";
      modules =
        modules
        ++ [
          {
            fileSystems."/" = {
              device = "/dev/disk/by-label/nixos";
              fsType = "ext4";
            };
            boot.loader.grub.device = "nodev";
            system.stateVersion = "26.05";
            services.rotation-fm = {
              enable = true;
              nats = {
                passwordHash = "$2a$11$hash";
                passwordFile = "/run/secrets/nats-password";
              };
              share =
                {
                  enable = true;
                  passwordFile = "/run/secrets/share-password";
                }
                // lib.optionalAttrs (allow != null) {inherit allow;};
            };
          }
        ];
    }).config;
  local = machine null; # the local network, by default
  elsewhere = machine ["10.0.0.0/8"]; # not this machine's 127.0.0.1
  smbConf = config: config.environment.etc."samba/smb.conf".source;
  # "<script> rotation-fm /run/secrets/share-password": the script.
  passwordScript = lib.head (lib.splitString " " (lib.head local.systemd.services.samba-smbd.serviceConfig.ExecStartPre));
  home = local.home-manager.users.rotation-fm;
  expect = what: actual: wanted:
    lib.assertMsg (actual == wanted) "${what}: ${builtins.toJSON actual}, not ${builtins.toJSON wanted}";
in
  assert expect "the share's folder is an incoming folder, moved from" home.services.rotation-fm.incoming [
    {
      path = "/var/lib/rotation-fm/incoming";
      move = true;
    }
  ];
  assert lib.assertMsg (lib.elem "d /var/lib/rotation-fm/incoming 0750 rotation-fm users -" local.systemd.tmpfiles.rules) "the share's folder is not made";
  assert lib.assertMsg (lib.hasInfix "<type>_smb._tcp</type>" local.services.avahi.extraServiceFiles.rotation-fm-share) "the share is not announced";
  assert expect "the firewall" local.networking.firewall.allowedTCPPorts [445];
  assert expect "the password, before Samba starts" local.systemd.services.samba-smbd.serviceConfig.ExecStartPre ["${passwordScript} rotation-fm /run/secrets/share-password"];
    runCommand "rotation-fm-share" {nativeBuildInputs = [samba util-linux];} ''
      bash ${./share-check.sh} ${smbConf local} ${smbConf elsewhere} ${passwordScript}
      touch $out
    ''
