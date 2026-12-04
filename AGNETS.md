# AGENTS.md

## Project Overview

This project is a literature retrieval and analysis application that uses PubMed and an LLM to investigate the biological functions and roles of metabolites.

The application is intended for scientific researchers, including users who may not have programming or computational biology experience.

Prioritize scientific accuracy, reproducibility, maintainability, and clear user-facing results.

## 1. General Coding Rules

### Scope of changes
- Only modify files and code necessary to complete the user's explicitly requested task.
- Do not perform unrelated refactoring, restructuring, cleanup, or optimization.
- If you identify unrelated improvements, explain them and ask for permission before implementing them.
- Preserve existing functionality unless changing it is necessary for the requested task.
- Before making substantial changes, inspect the relevant existing implementation and understand how it interacts with the rest of the application.
- Prefer small, focused changes over broad rewrites.
- Do not introduce unnecessary abstractions, complexity, or dependencies.

### Preserve existing work
- Never overwrite or discard existing user changes.
- Do not delete user data, research results, configuration files, environment files, API keys, or other project resources without explicit permission.
- Do not replace existing configuration with assumed defaults.
- If a requested change could affect existing data or configuration, explain the potential consequences and ask before proceeding.

### Dependencies
- Ask for explicit permission before installing, upgrading, or removing Python packages.
- Do not silently change dependency versions or project environment configuration.
- If a new dependency appears necessary, explain why before installing it.

## 2. Git and GitHub Restrictions

**The following restrictions are mandatory:**

- Never create a Git commit.
- Never push changes to GitHub or any other remote repository.
- Never publish, merge, or submit changes to a remote repository.
- Never attempt to bypass these restrictions through another tool or workflow.
- Do not perform destructive Git operations, including `git reset --hard`, deleting branches, or discarding uncommitted changes.
- Git status, diffs, and history may be inspected.
- Ask for permission before modifying Git state, including creating or switching branches, stashing changes, resetting, or other operations that affect the repository state.

The user is responsible for reviewing and committing changes.

## 3. API Usage and External Services

- Do not make live OpenAI API calls without explicit user authorization.
- Do not make live PubMed or NCBI API calls without explicit user authorization.
- Do not make other external API calls that could incur costs, consume quotas, or modify external data without authorization.
- Prefer mocked API responses, fixtures, and other offline testing methods.
- Never expose, print, log, or include API keys or other secrets in source code, reports, or diagnostic output.
- Do not modify API configuration or credentials without permission.

## 4. Scientific Accuracy and Literature Analysis

Scientific reliability is a primary requirement of this application. Do not prioritize retrieval volume or summary completeness over the accuracy of the evidence.

### Evidence-supported claims
- Biological claims must be supported by the retrieved literature.
- Distinguish experimentally demonstrated findings from hypotheses, proposed mechanisms, and associations.
- Do not imply causation when a paper only demonstrates an association.
- Do not invent biological functions, mechanisms, experimental findings, or citations.
- Do not fill gaps in the literature with unsupported assumptions.

### Biological context
- Clearly distinguish findings across species, tissues, cell types, experimental models, and experimental conditions.
- Do not present findings from one biological context as established facts in another.
- Do not automatically transfer findings from human or animal studies to plants, or vice versa.
- Preserve relevant experimental context when summarizing findings.

### Citation integrity
- Every PMID cited in a generated summary must correspond to a retrieved paper.
- Citations must support the claims associated with them.
- Validate citations against the PMIDs available to the specific analysis.
- Never invent citations or substitute unrelated references.
- Do not include references in an export that are not actually cited in the corresponding summary, unless explicitly requested.

### Insufficient or conflicting evidence
- Communicate uncertainty when the available literature is insufficient, ambiguous, or contradictory.
- Distinguish between finding no relevant literature and establishing that a metabolite has no biological function.
- Do not interpret a lack of retrieved evidence as proof that a biological role does not exist.
- Preserve contradictory findings rather than silently selecting one interpretation.

### Peptide-specific requirements
- Only evidence about the exact standalone peptide may contribute to that peptide's biological function summary.
- Papers investigating larger peptides or proteins that merely contain the target amino acid sequence must not be treated as evidence about the standalone peptide.
- If an abstract does not provide sufficient information to establish that the exact standalone peptide was investigated, do not use it as supporting evidence.
- Do not attribute the biological activity of a larger peptide or protein to an individual peptide sequence.
- Do not introduce one-letter amino acid sequence searches or broaden peptide retrieval strategies without explicit user approval.
- Preserve existing peptide normalization and filtering behavior unless changes are necessary for the requested task and their effects are explained.

### Summary length and conciseness
- Every generated biological summary must be exactly **one sentence**.
- Summaries must be concise and prioritize the most important supported findings.
- Do not produce unnecessarily long sentences that combine numerous independent claims merely to satisfy the one-sentence requirement.
- Do not sacrifice scientific accuracy or appropriate qualifications for brevity.
- If the evidence is limited, communicate that limitation concisely.

### Search methodology
- Do not silently broaden, narrow, or otherwise alter PubMed search strategies.
- Do not silently change peptide filtering, abstract selection, or evidence-selection criteria.
- Explain proposed changes to retrieval methodology and their expected effects on coverage, relevance, and scientific accuracy.
- Preserve the distinction between general literature retrieval and context-specific retrieval.

## 5. LLM Prompts and Model Behavior

- LLM prompts are part of the scientific methodology of this application.
- Prompt changes are permitted when necessary to complete the explicitly requested task.
- Explain what was changed in a prompt and why.
- Preserve structured response validation and citation validation.
- Do not weaken validation requirements simply to make model responses pass.
- Ensure that general and context-specific analyses follow their respective evidence requirements.
- Ensure that model-generated summaries remain concise and exactly one sentence.

## 6. Testing Requirements

### General testing expectations
- Run relevant existing tests before and after making changes when practical.
- Add or update tests for new functionality and changed behavior.
- Test basic successful functionality as well as important failure cases.
- Use mocks and fixtures instead of live external API calls unless explicitly authorized.
- Do not modify or remove tests merely to make the test suite pass.
- Do not claim that tests passed if they were not actually executed.
- Clearly report tests that failed, were skipped, or could not be run.

### Project-specific testing expectations
When modifying literature retrieval, analysis, or export functionality, consider the following:

- Successful PubMed retrieval and abstract processing.
- Empty search results.
- Failed retrieval or unavailable abstracts.
- Filtering that removes all retrieved abstracts.
- Correct PMID deduplication and citation validation.
- Correct handling of overlapping general and context-specific search results.
- Independent handling of general and context-specific analysis failures.
- Correct behavior when no keyword is provided.
- Correct handling of model errors and invalid structured responses.
- Preservation of token usage and cost reporting.
- Correct PDF, CSV, and Excel output.
- Enforcement of the one-sentence summary requirement.
- Enforcement of exact standalone peptide evidence requirements.

Do not assume every test is relevant to every change. Select tests appropriate to the requested task and explain any important testing limitations.

## 7. Communication and Implementation Workflow

### Before implementation
For substantial changes:
- Briefly explain the intended implementation approach.
- Identify the files likely to be affected.
- Point out important design decisions or potential risks.
- Ask for clarification when requirements are ambiguous or a decision could materially affect scientific behavior.

Do not ask unnecessary questions about details that can be reasonably determined from the existing implementation.

### After implementation
Provide a concise report containing:
- What changed.
- Why the changes were necessary.
- Which files were modified.
- Which tests were executed and their results.
- Any known limitations, unresolved issues, or recommended follow-up work.

Explain important implementation decisions and reasoning concisely so the user can understand and review the changes.

Do not overwhelm the user with routine implementation details.

### User approval
- Do not independently expand the scope of a task.
- Ask before making changes that go beyond the user's request.
- Ask before making changes to dependencies, external services, configuration, or persistent user data.
- Do not interpret a request to implement a feature as permission to commit, push, publish, or deploy it.

## 8. Final Principle

The user must remain in control of the project.

Prioritize correctness, transparency, and focused implementation over speed or unnecessary code changes. When uncertain about a scientific or architectural decision, explain the uncertainty and ask rather than silently making assumptions.