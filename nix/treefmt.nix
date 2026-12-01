# treefmt module, evaluated by pkgs.treefmt.withConfig in flake.nix.
{ toolbox }:
{ pkgs, lib, ... }:
let
  # mypy checks whole packages, so the file list treefmt passes is ignored.
  mypy =
    dir:
    {
      modules ? [ "." ],
      extraPythonPackages ? [ ],
    }:
    {
      command = pkgs.runtimeShell;
      options = [
        "-euc"
        ''
          cd ${dir}
          export PYTHONPATH=${pkgs.python3.pkgs.makePythonPath extraPythonPackages}
          exec mypy --config-file ../../pyproject.toml ${lib.escapeShellArgs modules}
        ''
      ];
      includes = [ "${dir}/*.py" ];
    };
in
{
  runtimeInputs = [
    pkgs.deadnix
    pkgs.mypy
    pkgs.nixfmt
    pkgs.ruff
    pkgs.statix
  ];
  settings.formatter = {
    mypy-packages-rest = mypy "packages/rest" {
      modules = [ "src/rest" ];
    };
    mypy-packages-transferwise = mypy "packages/transferwise" {
      modules = [ "src/transferwise" ];
      extraPythonPackages = [ toolbox.rest ];
    };
    mypy-packages-harvest = mypy "packages/harvest" {
      modules = [
        "src/harvest"
        "src/harvest_exporter"
        "src/harvest_rounder"
      ];
      extraPythonPackages = [
        toolbox.rest
        toolbox.transferwise
        pkgs.python3.pkgs.rich
      ];
    };
    mypy-packages-kimai = mypy "packages/kimai" {
      modules = [
        "src/kimai"
        "src/kimai_exporter"
      ];
      extraPythonPackages = [
        toolbox.rest
        toolbox.transferwise
      ];
    };
    mypy-packages-quipu-invoicer = mypy "packages/quipu-invoicer" {
      modules = [
        "src/quipu_api"
        "src/quipu_invoicer"
      ];
      extraPythonPackages = with pkgs.python3.pkgs; [
        click
        click-option-group
        types-requests
      ];
    };
    mypy-packages-sevdesk-api = mypy "packages/sevdesk-api" {
      modules = [ "src/sevdesk_api" ];
    };
    mypy-packages-sevdesk-invoicer = mypy "packages/sevdesk-invoicer" {
      modules = [
        "src/sevdesk_invoicer"
        "src/sevdesk_wise_importer"
        "src/sevdesk_tax_estimator"
      ];
      extraPythonPackages = [ toolbox.sevdesk-api ];
    };
    mypy-packages-wise-exporter = mypy "packages/wise-exporter" {
      extraPythonPackages = [ pkgs.python3.pkgs.rsa ];
    };
    mypy-packages-harvest-invoicer = mypy "packages/harvest-invoicer" {
      modules = [ "src/harvest_invoicer" ];
      extraPythonPackages = with pkgs.python3.pkgs; [
        (pkgs.python3.pkgs.toPythonModule toolbox.harvest-exporter)
        flask
        click
        jinja2
        pydantic
        pydantic-settings
        authlib
        waitress
      ];
    };
    mypy-packages-paperless-cli = mypy "packages/paperless-cli" {
      modules = [ "src/paperless_cli" ];
    };
    mypy-packages-working-days-calculator = mypy "packages/working-days-calculator" {
      modules = [ "src/working_days_calculator" ];
    };
    mypy-packages-sevdesk-cli = mypy "packages/sevdesk-cli" {
      modules = [ "src/sevdesk_cli" ];
      extraPythonPackages = [ toolbox.sevdesk-api ];
    };
    mypy-packages-ecbx = mypy "packages/ecbx" {
      modules = [ "src/ecbx" ];
      extraPythonPackages = with pkgs.python3.pkgs; [
        click
        rich
        types-requests
      ];
    };

    ruff-check = {
      command = "ruff";
      options = [
        "check"
        "--fix"
      ];
      includes = [ "*.py" ];
    };
    ruff-format = {
      command = "ruff";
      options = [ "format" ];
      includes = [ "*.py" ];
    };
    nixfmt = {
      command = "nixfmt";
      includes = [ "*.nix" ];
    };
    deadnix = {
      command = "deadnix";
      options = [ "--edit" ];
      includes = [ "*.nix" ];
    };
    # statix fix takes a single target
    statix = {
      command = pkgs.runtimeShell;
      options = [
        "-euc"
        ''
          for file in "$@"; do
            statix fix "$file"
          done
        ''
        "statix-fix"
      ];
      includes = [ "*.nix" ];
    };
  };
}
