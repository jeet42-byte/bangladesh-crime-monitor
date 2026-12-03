# Ethics and compliance checklist: Papers 1, 2 and Study 1

Checked against:
- COPE (followed by Elsevier, Springer, Taylor & Francis and Wiley)
- Elsevier's research-ethics and generative-AI policies
- the AoIR Internet Research Ethics Guidelines 3.0 (2019)
- the Menlo Report (ICT research ethics)
- the British Society of Criminology Statement of Ethics

Not legal advice. **[CHECK]** = confirm with the supervisor or the journal.

## Before any submission (all papers)

- [ ] **Written ethics decision** from the UIU supervisor or committee (approval, or a written exemption). Archive it on OSF.
- [ ] **AI-use declaration** in each manuscript:
  - Gemini, for coding Paper 2's articles
  - Claude, for code, analysis support and drafting
  - AI-assisted screening and charting suggestions in Paper 1
  - Authors take full responsibility; AI tools are not authors.
- [ ] **Nothing claimed that was not done.** Second-reviewer checks, frame checks and ethics clearance are reported only with evidence. If a check was not done, say so.
- [ ] **Data availability statement** that names what is shared and what is withheld, and why.
- [ ] **ORCID** for every author; **CRediT** contributor roles.

## Paper 1: scoping review
- [x] No human participants. Ethics: *"Not required; the study synthesises published literature."*
- [x] Follows PRISMA-ScR; protocol registered on OSF (retrospective, with deviations disclosed).
- [ ] Second-reviewer pilot and full check completed (κ reported), with the reviewer's declaration archived.
- [ ] The 11 flagged references checked against the originals.

## Paper 2: news-reported cybercrime
- [x] Public, published news from Internet Archive snapshots; rate-limited collection. **[CHECK the archive.org terms of use]**
- [x] Names of victims and accused **never released**; raw text kept private (git-ignored, laptop only, encrypted disk recommended).
- [ ] Released data = article URLs + coded fields at incident level only. **No article texts** (copyright).
- [ ] Methods state: Gemini model and version string, dates, temperature; that public news text was processed by a third-party AI service; free tier, so inputs may be used by the provider.
- [ ] Validation: two human coders, κ, and AI accuracy reported.

> **Ethics statement (draft):** *This study analyses publicly published news articles retrieved from the Internet Archive and involves no human participants. [Ethical review was not required / an exemption was confirmed by … on …]. Article texts were processed with Google Gemini ([model], [dates]). Only article URLs and structured codes are released; the dataset contains no names of victims or accused persons.*

## Study 1: email/DMARC census
- [x] Passive only: public DNS records plus one standard homepage request; no vulnerability testing, authentication, form use or port scanning.
- [x] Aggregate reporting only; no institution named as weak (raw and results files git-ignored).
- [x] Pre-registered on OSF **before** Round 1, with the pilot declared.
- [ ] 20% frame check completed by a second person (error rate reported), sheet archived.
- [ ] Private notification of spoofable banks and government bodies via BGD e-GOV CIRT (and Bangladesh Bank) **≥ 60 days before submission**. Keep the sent notices and the date.
- [ ] Wording on legality checked with the supervisor. **[CHECK the current cyber-security law]**

> **Ethics statement (draft):** *Measurement was strictly passive (public DNS records and a single standard request to each public homepage); no vulnerability testing, authentication or access to non-public systems took place. Results are reported in aggregate only. Institutions with spoofable domains were notified privately via BGD e-GOV CIRT at least 60 days before submission. [Ethics decision …]. Pre-registration: [OSF link].*

## AI-use declaration (draft, adapt per journal)
> *During this work the authors used Google Gemini ([model]) to code news articles against a fixed codebook (validated against two human coders; see Methods), and Anthropic's Claude to assist with writing analysis code and drafting text. The authors reviewed and edited all outputs and take full responsibility for the content.*
