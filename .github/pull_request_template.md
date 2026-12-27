## Description
<!--- Describe your changes in detail -->

## Motivation & Context
<!--- Why is this change required? What problem does it solve? -->
<!--- Link to related tracking action or issue if applicable -->

## Type of Change
- [ ] Bug fix (non-breaking change which fixes an issue)
- [ ] New feature (non-breaking change which adds functionality)
- [ ] Breaking change (fix or feature that would cause existing functionality to not work as expected)
- [ ] Documentation / LaTeX update
- [ ] Refactoring / Chore

## Evidence Status (per `AGENTS.md`)
- [ ] `proposed` (idea or render)
- [ ] `specified` (documented design / contract)
- [ ] `implemented` (inspectable implementation)
- [ ] `locally checked` (named software check / host test / simulation)
- [ ] `benchmark observation` (dataset, split, model, and run identity linked)
- [ ] `physically measured` (identified hardware and procedure linked)

## Contract Impact
- [ ] No contract changes
- [ ] `docs/WIRE_FORMAT_v1.md` (synchronized `firmware/` and `gateway/` updates)
- [ ] `docs/SENSOR_SCALING_CONTRACT.md`
- [ ] `docs/GATEWAY_API_v1.json`
- [ ] ADR added/updated under `docs/adr/`

## Verification & Testing
<!--- Please describe how you tested your changes -->
- [ ] Python unit tests (`uv run pytest`)
- [ ] Firmware host unit tests (`cd firmware/test && ...`)
- [ ] Linter & formatting passed (`uv run ruff check` / `uv run ruff format`)
- [ ] Proposal / Thesis compilation verified (`pdflatex` / `latexmk`)

## Checklist
- [ ] My code follows the repository engineering and style guidelines
- [ ] I have performed a self-review of my own code
- [ ] I have commented my code, particularly in hard-to-understand areas
- [ ] I have made corresponding changes to the documentation/tracker
- [ ] My changes generate no new warnings
