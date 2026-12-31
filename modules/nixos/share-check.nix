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
}: let
  machine = {
    allow ? null,
    incoming ? [],
  }:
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
              inherit incoming;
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
  local = machine {}; # the local network, by default; no incoming folder
  elsewhere = machine {allow = ["10.0.0.0/8"];}; # not this machine's 127.0.0.1
  # The iMac: an incoming folder on the big disk.
  imac = machine {incoming = [{path = "/home/incoming";} {path = "/srv/other";}];};
  smbConf = config: config.environment.etc."samba/smb.conf".source;
  # "<script> rotation-fm /run/secrets/share-password": the script.
  passwordScript = lib.head (lib.splitString " " (lib.head local.systemd.services.samba-smbd.serviceConfig.ExecStartPre));
  home = local.home-manager.users.rotation-fm;
  expect = what: actual: wanted:
    lib.assertMsg (actual == wanted) "${what}: ${builtins.toJSON actual}, not ${builtins.toJSON wanted}";
  offered = config: lib.head (lib.filter (lib.hasPrefix "path=") (lib.splitString "\n" (builtins.readFile (smbConf config))));
in
  assert expect "the share offers the first incoming folder" (offered imac) "path=/home/incoming";
  assert expect "the incoming folders, the share's not added again, its move kept" imac.home-manager.users.rotation-fm.services.rotation-fm.incoming [
    {
      path = "/home/incoming";
      move = false;
    }
    {
      path = "/srv/other";
      move = false;
    }
  ];
  assert lib.assertMsg (!(lib.any (lib.hasInfix "incoming") imac.systemd.tmpfiles.rules)) "the module touches a folder it didn't make";
  assert expect "without incoming folders, the share's own" (offered local) "path=/var/lib/rotation-fm/incoming";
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
    runCommand "rotation-fm-share" {nativeBuildInputs = [samba];} ''
      bash ${./share-check.sh} ${smbConf local} ${smbConf elsewhere} ${passwordScript}
      touch $out
    ''
