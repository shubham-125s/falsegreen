# Windows equivalent of the Makefile. Usage: .\make.ps1 <setup|lint|test|eval|report|reproduce|explainer>
#   .\make.ps1 eval [verifier]       (default b0; like make eval VERIFIER=b0)
#   .\make.ps1 report runs\<id>      (like make report RUN=runs/<id>)
param(
    [Parameter(Mandatory = $true)]
    [ValidateSet('setup', 'lint', 'test', 'eval', 'report', 'reproduce', 'explainer')]
    [string]$Target,
    [string]$Arg = ''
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
    'eval' {
        $verifier = if ($Arg) { $Arg } else { 'b0' }
        Invoke-Step uv run python -m falsegreen.eval.run --verifier $verifier
    }
    'report' {
        if (-not $Arg) { Write-Output 'usage: .\make.ps1 report runs\<id>'; exit 2 }
        Invoke-Step uv run python -m falsegreen.eval.report $Arg
    }
    'reproduce' { Invoke-Step uv run python -m falsegreen.eval.reproduce }
    'explainer' {
        Invoke-Step uv run python -m falsegreen.explainer
        Push-Location video
        try { Invoke-Step npm ci; Invoke-Step npm run render } finally { Pop-Location }
    }
}
