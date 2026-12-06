# Windows equivalent of the Makefile. Usage: .\make.ps1 <setup|lint|test|eval|report>
param(
    [Parameter(Mandatory = $true)]
    [ValidateSet('setup', 'lint', 'test', 'eval', 'report')]
    [string]$Target
)

function Invoke-Step {
    & $args[0] $args[1..($args.Count - 1)]
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
}

switch ($Target) {
    'setup' {
        Invoke-Step uv sync
        Invoke-Step uv run pre-commit install
    }
    'lint' {
        Invoke-Step uv run ruff check .
        Invoke-Step uv run ruff format --check .
        Invoke-Step uv run mypy
    }
    'test' { Invoke-Step uv run pytest }
    default { Write-Output "${Target}: not implemented" }
}
