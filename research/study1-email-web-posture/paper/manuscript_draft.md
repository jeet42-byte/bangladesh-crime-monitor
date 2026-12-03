# Can anyone send email as a Bangladeshi bank? A pre-registered passive census of email-authentication and web-transport security in Bangladesh

**Draft 0, 3 Dec 2026: Introduction, Background and Methods.** Results and Discussion follow once Round 1 data are analysed. **[CHECK]** marks facts to verify before submission. **[R]** marks numbers that come from the data.

[Author]¹ · ¹ [Affiliation] · ORCID [ ]

Pre-registration: OSF, https://osf.io/ma79c (registered 3 Dec 2026; embargoed until 30 Jun 2027)

---

## Abstract (write last; ≤ 250 words)

*Background.* … *Methods.* Passive census of SPF, DKIM, DMARC, DNSSEC and HTTPS/TLS configuration for 322 Bangladeshi banks, mobile financial service (MFS) providers, government bodies and universities, plus 104 matched institutions in India, Pakistan, Sri Lanka and Nepal. *Results.* [R] … *Conclusions.* …

**Keywords:** email spoofing; DMARC; phishing; internet measurement; Bangladesh; South Asia; cybercrime prevention

---

## 1. Introduction

Phishing is the most common first step in fraud against bank and mobile-money customers, and impersonating a trusted sender is its core technique **[CHECK: cite APWG / Verizon DBIR latest]**. In Bangladesh the stakes are concrete. The 2016 theft of US$81 million from Bangladesh Bank began with spear-phishing emails to bank staff **[CHECK cite]**. Fraud through mobile financial services (bKash, Nagad, Rocket) now affects millions of users **[CHECK: Bangladesh Bank / BFIU figures]**. A news-based dataset of reported cybercrime shows impersonation of banks, MFS providers and government agencies recurring across 2018–2026 ([Paper 2], forthcoming).

Email has a standard, inexpensive defence against exact-domain impersonation. Three DNS-published mechanisms let receiving mail servers check whether a message claiming to come from `bank.com.bd` really does:
- **SPF** (RFC 7208) lists the servers allowed to send for a domain.
- **DKIM** (RFC 6376) signs messages cryptographically.
- **DMARC** (RFC 7489) tells receivers what to do when both checks fail: nothing (`p=none`), mark as suspicious (`p=quarantine`), or refuse (`p=reject`).

A domain without an enforcing DMARC policy can be **spoofed**: anyone can send mail that appears to come from it, and many receivers will deliver it. Global measurements show deployment is rising but enforcement remains limited (Maroofi et al., 2021; Cesar, Holz & Jonker, 2026). National studies of individual sectors find most domains spoofable: 90% of Iraq's higher-education domains, for example (Khalil & Alamori, 2026).

For Bangladesh, the evidence is thin and of a different kind. Studies of Bangladeshi web security have mostly **actively scanned** small samples of 20–40 government, financial or university websites for application vulnerabilities (Masum et al., 2022; Rifat et al., 2023; Janny et al., 2025). They report transport-security weaknesses: 56% of sites had insecure TLS in 2019 (Moniruzzaman et al., 2019) and 72% of private-sector sites had SSL problems in 2024 (Dolon et al., 2024). **None measures email authentication.** The only Bangladesh-specific email data we found reports where 719 government domains send DMARC reports, inside a global study of country-code domains. It covers government only and DMARC only, and gives no spoofability rate (Cesar et al., 2026). The sectors that fraudsters impersonate most (banks, MFS providers, universities) have not been measured, and nothing is known about what distinguishes well-protected institutions from poorly protected ones.

This paper fills that gap with a **pre-registered, passive census** of 322 Bangladeshi institutions and a matched benchmark of 104 institutions in four neighbouring countries. We ask:
- **RQ1.** What share of Bangladeshi institutional domains are spoofable, overall and by sector, and how common are basic web-transport weaknesses?
- **RQ2.** Which organisational and infrastructure factors predict spoofability? We pre-registered three hypotheses:
  - **H1:** the financial sector is better protected than universities.
  - **H2:** large managed mail providers are better protected than self-hosted mail.
  - **H3:** private institutions are better protected than public ones within a sector.
- **RQ3.** How does Bangladesh compare with India, Pakistan, Sri Lanka and Nepal on matched institutions (**H4**)?

Two exploratory questions concern where DMARC failure reports are sent (a data-sovereignty issue raised by Cesar et al., 2026) and whether spoofable banks and MFS providers appear more often in news-reported fraud.

**Contributions.**
1. The first multi-sector measurement of email authentication in Bangladesh, extending beyond government to the financial and education sectors.
2. Models of the predictors of weak protection, which single-country census studies have not provided.
3. A like-for-like South Asian benchmark.
4. An open, pre-registered, strictly passive design that can be repeated over time and in other countries.
5. Practical, sector-specific recommendations for regulators (Bangladesh Bank, BTRC, BGD e-GOV CIRT, UGC).

## 2. Background

### 2.1 How email authentication prevents spoofing
- SMTP lets any sender claim any `From:` address.
- SPF authorises sending IP addresses for the envelope domain. It fails open if the record ends in `~all` or `?all`, and breaks if it needs more than 10 DNS lookups (RFC 7208 §4.6.4).
- DKIM attaches a signature verifiable with a public key published under a *selector*. Selectors cannot be listed passively, so DKIM presence can only be estimated as a lower bound.
- DMARC ties both checks to the visible `From:` domain ("alignment") and publishes a policy and reporting addresses (`rua` for aggregate reports, `ruf` for failure reports).
- **Only an enforcing DMARC policy** (`quarantine` or `reject`, applied to 100% of mail) instructs receivers to act on failure. That is the basis of our primary outcome.
- Since 2024, Google, Yahoo and Microsoft require DMARC from bulk senders **[CHECK dates]**, which has pushed deployment up worldwide (Cesar et al., 2026).

### 2.2 Measuring email and web security at scale
- Internet-measurement research has tracked SPF and DMARC adoption since the mid-2010s, using large domain lists and passive DNS (Durumeric et al., 2015; Hu & Wang, 2018; Maroofi et al., 2021; Cesar et al., 2026).
- A recent strand of **national census studies** measures every institution in a defined sector:
  - Iraqi universities (Khalil & Alamori, 2026)
  - Maldivian government and listed-company websites (Waheed & Alazab, 2026)
  - studies in Italy, Brazil and Canada **[CHECK citations]**
- This design suits policy questions better than random samples, because each institution is individually accountable and regulators can act on sector-level results.
- **Passive measurement** (reading what every mail server and browser already reads) avoids the legal and ethical problems of active vulnerability scanning without permission (Menlo Report; Dittrich & Kenneally, 2012).

### 2.3 The Bangladeshi context
- Bangladesh's financial system combines about 61 scheduled banks with one of the world's largest mobile-money markets **[CHECK: Bangladesh Bank MFS statistics]**.
- Bangladesh Bank's ICT Security Guideline sets security expectations for banks **[CHECK whether it mentions email authentication]**.
- BGD e-GOV CIRT issues advisories to government bodies.
- Unlike India, where the central bank moved banks to a protected `.bank.in` namespace in 2025 to fight impersonation **[CHECK exact circular and date]**, Bangladesh has no sector-specific domain or email-authentication mandate **[CHECK]**.
- Universities are a separate risk: large populations of students and staff, frequent official notices, and, as our frame-building found, frequent use of free webmail for official contact.

## 3. Methods

The study was pre-registered on OSF before any main data were collected (https://osf.io/ma79c, 3 Dec 2026). Code and frame files are fixed at a dated public git commit made before registration. Deviations from the registration are reported in Supplement S1.

### 3.1 Sampling frame
We built a **census frame** from official lists, archived with access dates:
- **Finance:** Bangladesh Bank and all scheduled banks (Bangladesh Bank list), plus MFS and payment-service providers.
- **Government:** all ministries and divisions (national portal) and 30 national agencies named in advance.
- **Universities:** all public and private universities (University Grants Commission lists; the private list was accessed 28 Nov 2026).

Each institution's official website domain was drafted, then verified automatically (by matching the homepage title) and, where that failed, by browser and web search. Twelve drafted domains were corrected.

**Exclusions:** institutions not operating (*n* = 3) or without an official domain (*n* = 1). Institutions sharing one domain were counted once (*n* = 3 MFS services run on their parent bank's domain).

**Final frame: 322 institutions.**
- **Finance:** 72. Bangladesh Bank, 60 scheduled banks of which 9 foreign (analysed separately), and 11 MFS/payment providers.
- **Government:** 88. 58 ministries and divisions, 30 agencies.
- **Universities:** 162. 49 public, 113 private.

A second person independently checked a stratified random 20% (*n* = 65) **[R: error rate]**.

**Mail and alternate domains.** Where an institution's homepage or contact page published email addresses on a different organisational domain, that **mail domain** was also measured and used as the primary domain for email outcomes. A documented manual decision list (`mail_domain_decisions.csv`) separated genuine mail domains from links to other organisations and template placeholders. Five universities with a second live domain listed by the regulator had it measured as an **alternate domain**.

**Benchmark.** For India, Pakistan, Sri Lanka and Nepal we selected, by the same rules, the central bank, the 10 largest commercial banks by total assets, five matched ministries (finance, home/interior, foreign affairs, ICT, health) and the 10 leading universities (*n* = 104). Bangladesh's matched group (*n* = 26) followed the same rules **[CHECK: cite sources for asset and university rankings]**.

### 3.2 Measurement
All measurement was passive and ran from a residential connection in Bangladesh. **[R: dates of Round 1, benchmark, Round 2]**

For each domain:
- **DNS queries through two public resolvers** (1.1.1.1 and 8.8.8.8): MX, apex TXT (SPF), `_dmarc` TXT, DS, CAA, `_mta-sts` and `_smtp._tls` TXT. SPF includes were followed to count DNS lookups. DKIM was probed with 30 common selectors.
- **DNSSEC validation:** the AD flag from a validating resolver.
- **Website hosting network:** IP-to-ASN mapping (Team Cymru).
- **One standard HTTPS and one HTTP request** to the homepage.
- **One TLS handshake each, restricted to TLS 1.0 and to TLS 1.1.**
- **Pacing:** at most one domain per second.

Every raw response was stored with a timestamp before any variable was derived. No vulnerability probing, authentication, form submission or port scanning took place.

### 3.3 Outcomes
The **primary outcome** is *spoofable*.
- A domain is **protected** only if it has exactly one valid DMARC record with `p=quarantine` or `p=reject` and `pct` absent or 100. Every other domain is spoofable.
- **Sensitivity versions:**
  - **strict:** only `reject` protects
  - **lenient:** `p=none` combined with SPF `-all` also counts as protected
- We also report `any_domain_spoofable`, which is true when the website, mail or alternate domain is spoofable.

**Secondary outcomes:**
- an email posture score (0–10)
- a web posture score (0–6)
- individual indicators: SPF validity, DKIM detected, DNSSEC validation, HTTPS with a valid certificate, HTTP→HTTPS redirect, acceptance of TLS 1.0/1.1, HSTS, frame protection, MIME-sniffing protection, and the country of DMARC report destinations

Definitions are implemented in code with unit tests (Supplement S2).

**Predictors:**
- sector group (finance, government, education)
- ownership (public, private, foreign, mixed)
- mail provider, grouped from MX hosts (large managed = Google/Microsoft; self-hosted; Bangladeshi provider or government mail; other foreign; none)
- domain type (`.gov.bd`, `.ac.bd`/`.edu.bd`, other `.bd`, generic/foreign)
- hosting network (Bangladeshi, CDN or global cloud, other foreign)

### 3.4 Analysis
As pre-registered, the analysis covers domestic institutions (*n* = 313), with foreign banks reported separately, using Round 1 values.

- **RQ1:** proportions with Wilson 95% CIs. A χ² test of spoofable × sector group, using a permutation test if expected counts fall below 5, followed by Holm-adjusted pairwise Fisher exact tests.
- **RQ2:** logistic regression of *spoofable* on all predictors.
  - Pre-specified rule: if any variance inflation factor reached 5, domain type (largely determined by sector) was dropped from the main model and the full model was reported as a sensitivity analysis.
  - Firth penalised regression was used if separation occurred.
- **RQ3:** Fisher exact tests of Bangladesh vs each neighbour, Holm-adjusted.
- **Stability:** Round 1 vs Round 2 agreement (Cohen's κ).
- **Inference:** all tests two-sided at α = .05, with conclusions based on effect sizes and CIs.

Analysis used Python 3 (pandas, SciPy, statsmodels).

### 3.5 Ethics
- **No human participants, no personal data.** Measurement read only information that institutions publish so that any mail server or browser can use it.
- Following the Menlo Report's principles of beneficence and respect for law, we:
  1. **avoided any active testing**
  2. **report results only in aggregate**, naming no institution as weak
  3. **notified spoofable financial and government institutions privately** through BGD e-GOV CIRT (and Bangladesh Bank for banks) at least 60 days before submission **[R: number notified, date]**
- **Ethics decision:** [UIU decision **CHECK**].
- **AI-use statement:** see the Declarations section.

## 4. Results *(pending: Round 1)*
4.1 Frame and data quality · 4.2 RQ1 prevalence by sector · 4.3 RQ2 predictors · 4.4 RQ3 regional benchmark · 4.5 Exploratory: report destinations; robustness

## 5. Discussion *(pending)*
- Key messages per sector.
- Policy:
  - a Bangladesh Bank requirement for DMARC `reject` for banks and MFS
  - a `.gov.bd` default policy via BCC mail
  - UGC guidance for universities, including ending free webmail for official contact
  - a protected namespace like `.bank.in`
- Limitations:
  - DKIM is a lower bound
  - a single vantage point; geo-blocking affected web measures only
  - a point-in-time measurement
  - a regulator list with errors
  - association, not causation

## Declarations
- **Pre-registration:** https://osf.io/ma79c
- **Data and code:** aggregate tables, code and frame at [repository/OSF]. Per-institution results are withheld to avoid enabling attacks.
- **AI use:** Anthropic's Claude assisted with writing measurement and analysis code and drafting text; the authors reviewed all outputs and take full responsibility.
- **Competing interests:** none.
- **Funding:** none.

## References (draft: verify every entry)
- Cesar, G. L., Holz, R., & Jonker, M. (2026). Longitudinal analysis of DMARC across country code top-level domains. *IEEE/IFIP NOMS 2026*.
- Dittrich, D., & Kenneally, E. (2012). *The Menlo Report: Ethical principles guiding information and communication technology research*. U.S. Department of Homeland Security.
- Dolon, R. H., Ridowan, M., & Mouri, I. J. (2024). The resilience of Digital Bangladesh: A case study on web vulnerabilities in the private sector of Bangladesh. *ACM conference proceedings*. https://doi.org/10.1145/3723178.3723203
- Durumeric, Z., et al. (2015). Neither snow nor rain nor MITM… An empirical analysis of email delivery security. *ACM IMC 2015*.
- Hu, H., & Wang, G. (2018). End-to-end measurements of email spoofing attacks. *USENIX Security 2018*. **[CHECK]**
- Janny, S. H. K., et al. (2025). Cyber security threats and web vulnerability analysis of higher educational institutions in Bangladesh. *Bulletin of Electrical Engineering and Informatics*. https://doi.org/10.11591/eei.v14i6.9349
- Khalil, R. A., & Alamori, B. (2026). Email authentication posture of Iraqi higher education: A passive DNS census of university and college domains. *Research Square* (preprint). https://doi.org/10.21203/rs.3.rs-11563211/v1
- Kucherawy, M., & Zwicky, E. (2015). *RFC 7489: Domain-based Message Authentication, Reporting, and Conformance (DMARC)*. IETF.
- Kitterman, S. (2014). *RFC 7208: Sender Policy Framework (SPF)*. IETF.
- Crocker, D., Hansen, T., & Kucherawy, M. (2011). *RFC 6376: DomainKeys Identified Mail (DKIM) Signatures*. IETF.
- Maroofi, S., Korczyński, M., Hölzel, A., & Duda, A. (2021). Adoption of email anti-spoofing schemes: A large scale analysis. *IEEE Transactions on Network and Service Management*. https://doi.org/10.1109/tnsm.2021.3065422
- Masum, M. A., Sachcha, M. R. I., & Nayem, A. (2022). Security analysis of government & financial websites of Bangladesh. *IJEME*. https://doi.org/10.5815/ijeme.2022.02.03
- Moniruzzaman, M., Chowdhury, F., et al. (2019). Measuring vulnerabilities of Bangladeshi websites. *IEEE ECCE 2019*.
- Rifat, M. A. K., Sultana, Y., & Hossain, B. M. M. (2023). Vulnerabilities assessment of financial and government websites: A developing country perspective. *IJIEEB*. https://doi.org/10.5815/ijieeb.2023.05.05
- Waheed, L., & Alazab, A. (2026). Measuring baseline web security posture: Tier-1 HTTP security header adoption in the Maldives and the WSHS-B governance metric. *Future Internet*. https://doi.org/10.3390/fi18060313
