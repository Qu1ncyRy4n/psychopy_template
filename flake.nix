{
  description = "cclab-rig — PsychoPy/Python experiment stack for the Cognitive Control Lab";

  inputs = {
    nixpkgs.url = "github:NixOS/nixpkgs/nixos-unstable";
    flake-utils.url = "github:numtide/flake-utils";
  };

  outputs = { nixpkgs, flake-utils, ... }:
    flake-utils.lib.eachDefaultSystem (system:
      let
        pkgs = nixpkgs.legacyPackages.${system};
      in
      {
        devShells.default = pkgs.mkShell {
          # The toolchain belongs to the project, not the user environment
          # (nix-config/docs/rust-toolchain.md). Dependencies are pinned
          # separately by uv.lock, so a Windows rig with no Nix still gets a
          # byte-identical environment from `uv sync --locked`.
          packages = with pkgs; [
            python312
            uv
            just

            # pyright must come from here: the PyPI package is a bootstrapper
            # that downloads Node at first run and fails in a sandbox with
            # "RuntimeError: nodeenv failed".
            pyright

            # ruff and mypy are also in the uv dev group so the rig and CI can
            # run them without Nix. Having them here too means `nix develop`
            # alone is a working shell.
            ruff
          ];

          shellHook = ''
            echo "cclab-rig devShell — python $(python --version 2>&1 | cut -d' ' -f2), pyright $(pyright --version 2>&1 | cut -d' ' -f2)"
            echo "run: just check-fast   (inner loop)   |   just check   (full gate)"
          '';
        };
      });
}
