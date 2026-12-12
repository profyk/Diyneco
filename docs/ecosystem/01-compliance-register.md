# Diyneco compliance register: laws, obligations and the controls that meet them

Status: **research draft, 2026-12-12. Not legal advice.** This register was compiled from
public sources (statutes, regulators' guidance and law-firm commentary, linked in each row) to
steer the engineering of the ecosystem. Every row marked **Attorney** must be confirmed by a
South African attorney (and a Zimbabwean one for section 9) before launch, as `START-HERE.md`
already requires. Where sources disagreed or a fact could not be confirmed, the row says so.

**How to read it.** *Who* is the party the law binds: **D** = Diyneco (the platform operator),
**P** = the property (hotel, lodge, guest house), **D+P** = both. *Control* is what the platform
does about it. *Status*: **Built** (in the code, with tests), **E1–E8** (the plan slice that
builds it, see `00-assessment-and-plan.md`), **Owner** (an action or decision for the owner
outside the code), **Attorney** (needs legal confirmation).

---

## 1. Data protection: POPIA (Protection of Personal Information Act 4 of 2013)

| # | Obligation | Who | Control in Diyneco | Status |
|---|---|---|---|---|
| 1.1 | Register the Information Officer (and any deputies) with the Information Regulator before they take up their duties (s55(2)); the Regulator's eServices portal or the emailed form. | D, and each P for its own guests | Diyneco names its Information Officer in the privacy notice and PAIA manual. Properties are reminded at onboarding that they are responsible parties for their guests. | **Owner**: register Diyneco's Information Officer. **E1 follow-up**: onboarding reminder. |
| 1.2 | PAIA manual (PAIA s51) published and kept current, naming the Information Officer. | D | Publish on the website's legal pages (Legal documents, D70, can hold it). | **Owner** (draft from the Regulator's template) |
| 1.3 | Lawful processing and minimality (s9–s11): collect only what the purpose needs. | D+P | Verification collects business identity, a representative and documents only; the representative's ID number is optional and encrypted; bank details are a document, never account numbers in clear. Guest ID numbers only where the hotel turns it on (D62). Marketplace bookings will copy to the hotel only what the stay needs (plan 3.4). | **Built** (E1, D62); **E3/E4** for bookings |
| 1.4 | Retention (s14): keep no longer than the purpose or a law requires, then delete or de-identify. | D+P | Guest retention per hotel (`guest_data_retention_days`, D59) with anonymisation. Retention schedule below (section 12). Verification documents: kept while the property is listed and for 5 years after the last decision (they are evidence of the decision), then deleted. | Guests **Built**; documents schedule **E1 follow-up** |
| 1.5 | Security safeguards (s19): appropriate technical and organisational measures. | D+P | Tenant isolation twice (RLS + repositories), encryption of sensitive fields, MFA for privileged staff, step-up for sensitive actions, audit log, private storage with signed URLs, card-data screening (D15). | **Built**; reviewed per slice |
| 1.6 | Operators (s20–s21): a written contract with every processor; processors must keep information secure. | D (as operator for hotels; and as responsible party using Supabase, Railway, Vercel, email and SMS providers) | Hotel terms include a data processing agreement (D70 `dpa` document kind). Diyneco signs or accepts DPAs with each sub-processor. | DPA document **Built** (D70); **Owner**: confirm sub-processor DPAs |
| 1.7 | Security compromises (s22): notify the Regulator and the affected people as soon as reasonably possible; the Regulator's 2025 fact sheet says through the eServices portal, with no risk threshold. | D+P | Incident runbook (05-operations-runbooks) to add: who decides, the portal route, templates for data subjects, the per-hotel export of who was affected (D59 export exists). | **E8** (runbook update) |
| 1.8 | Direct marketing by electronic means (s69): opt-in consent (Form 4 or substantially similar) before the first message, unless an existing customer of a similar product; every message names the sender and offers an opt-out. Regulator guidance note of 3 Dec 2024. | D | Travellers: marketing consent is a separate, unticked choice, stored with time and wording; transactional emails (confirmations) are not marketing; every marketing message carries an unsubscribe. Properties' leads (D83) already store consent text. | **E3** (accounts) and **E7** (notification preferences) |
| 1.9 | Cross-border transfer (s72): personal information may leave South Africa only to a recipient bound by adequate law, binding rules or an agreement, or with consent or another listed ground. | D | **Finding:** the staging database is in AWS `eu-west-1` (Ireland) through Supabase. Production must either be hosted in South Africa or rest on a s72 ground (a transfer agreement with the provider giving POPIA-level protection, disclosed in the privacy notice). `docs/ARCHITECTURE-GLOBAL.md` already intends an `af-south` cell. | **Owner + Attorney**: choose the production region and the s72 ground before real guest data |
| 1.10 | Data-subject rights (s23–s25): access, correction, deletion. | D+P | Guest export and anonymisation (D59); traveller self-service export and deletion request in the customer dashboard. | Guests **Built**; travellers **E3/E7** |
| 1.11 | Children's information (s34–s35): needs a competent person's consent. | P | Bookings record only the number and ages of children, never their names, unless the property needs a name at check-in. | **E4** |

Sources: [Information Regulator, Guidance Note on Information Officers](https://inforegulator.org.za/wp-content/uploads/2025/07/Guidance_Note_on_Information_Officers_.pdf); [PAIA manual template](https://inforegulator.org.za/wp-content/uploads/2020/07/PAIA-Manual-NOV-2023-English-Updated.docx.pdf); [Fact sheet on security compromises, 2025](https://inforegulator.org.za/wp-content/uploads/2025/08/Fact-Sheet-on-security-compromises-2.pdf); [Guidance note on direct marketing](https://inforegulator.org.za/?p=7427) and [CDH commentary](https://www.cliffedekkerhofmeyr.com/en/news/publications/2025/Sectors/Technology-Communications/Technology-and-Communications-Alert-29-january-Navigating-the-Information-Regulators-guidance-note-on-direct-marketing); [CMS on s72 transfers](https://cms.law/en/zaf/legal-updates/Managing-cross-border-data-transfers); [Michalsons on transfers](https://www.michalsons.com/focus-areas/privacy-and-data-protection/transfers-of-personal-information-outside-south-africa).

## 2. Consumer protection: CPA (Act 68 of 2008) and ECTA (Act 25 of 2002)

| # | Obligation | Who | Control in Diyneco | Status |
|---|---|---|---|---|
| 2.1 | **ECTA s43**: an online seller must show its full name and legal status, physical address, telephone, email, registration number, a description of the service, the full price including all taxes and fees, the terms, the cancellation and refund policy, payment security, and let the buyer review, correct and withdraw before placing the order. Failing this lets the consumer cancel (s43(3), 14 days; wording to confirm). | D+P (Diyneco as webtrader; the property as supplier of the stay) | Property pages show the property's registered name, registration number, address and business contact (added to the public projection in E1). Checkout shows the full price with VAT and fees, the policy, and a review step before payment. Diyneco's own details are in every page footer. | Projection fields **E1**; checkout **E4** |
| 2.2 | **ECTA s42(2)**: the 7-day electronic cooling-off (s44) does not apply to accommodation booked for a specific date or period. | — | No cooling-off right is shown for stays; the cancellation policy governs instead (2.3). | **E4** (wording) |
| 2.3 | **CPA s17**: a consumer may cancel an advance booking or reservation; the supplier may keep only a *reasonable* deposit or cancellation charge, judged by the nature of the service, the notice given, the chance to re-let and industry practice; **no charge where the booking cannot be honoured because of the death or hospitalisation of the person it was for.** The supplier carries the burden of showing the charge is reasonable. | P (the supplier), D (presents the policy) | Policies are tiers by notice period (e.g. 100 % refund more than 14 days out, sliding down to a set charge close to arrival), never "no refund in any case". A "non-refundable" rate is allowed only with a clear warning and is still subject to s17; the death-or-hospitalisation exception is a built-in refund path. Every policy is shown before payment and frozen on the booking. | **E4** (policy engine) + **Attorney** (wording, "non-refundable") |
| 2.4 | **CPA s22**: notices and terms in plain language. **s23**: displayed prices bind, save obvious errors corrected (s23 gives way to ECTA s43 online). Draft NCC price-display guidelines (Sept 2026, not final) would require all fees disclosed before payment. | D+P | Prices are computed on the server and shown all-in (VAT, fees) on search results and property pages; a price that changed between page and payment is re-confirmed (`PRICE_CHANGED`, existing code). | **E2/E4** |
| 2.5 | **CPA s29, s41**: no misleading representations. | D+P | "Verified" only after a real, attributed approval (D99); "Inspected" only after a physical inspection passed; ratings only from completed stays (E7); sponsored placements labelled (section 4). | **Built** (E1) / **E7** / **E8** |

Sources: [ECTA text (World Bank PPP library copy)](https://ppp.worldbank.org/public-private-partnership/sites/default/files/2024-09/South%20Africa_electronic%20communications%20and%20transactions%20act_EN.pdf) and [Michalsons on ECTA consumer provisions](https://www.michalsons.com/blog/consumer-protection-provisions-of-the-ect-act/2380); [Consumer Goods and Services Ombud explanatory note 4 of 2023 (s17)](https://thencc.org.za/wp-content/uploads/2020/11/Explanatory-note-4-of-2023.pdf); [Obiter on s17](https://www.scielo.org.za/pdf/obiter/v46n2/10.pdf); [CPA s23 (Acts Online)](https://www.acts.co.za/consumer-protection/23_disclosure_of_price_of_goods_or_services); [BusinessTech on draft price-display guidelines](https://businesstech.co.za/news/government/876163/new-guidelines-for-shelf-prices-product-labels-and-receipts-at-all-retailers-in-south-africa/).

## 3. Competition law: the Online Intermediation Platforms Market Inquiry (OIPMI)

| # | Obligation | Who | Control in Diyneco | Status |
|---|---|---|---|---|
| 3.1 | The Competition Commission's final report (31 July 2023) found that wide and narrow **price-parity** clauses in travel platforms' contracts harm competition; Booking.com agreed (2024) to remove both in South Africa. Market-inquiry remedies are binding unless challenged. | D | Diyneco's property terms contain **no rate, availability or conditions parity** of any kind: a property may sell cheaper on its own site or elsewhere. Nothing in ranking penalises a property for that. | **E1 follow-up** (terms draft, D70 `terms`) + **Attorney** |
| 3.2 | The inquiry also stressed SME and historically disadvantaged businesses' access and fair visibility. | D | Ranking is explained to properties and travellers (relevance, availability, price, rating; sponsored placements separate and labelled); no hidden "pay for rank". Commission rates are configurable per category or agreement, so SME terms are possible. | **E3/E8** |

Sources: [UCT library summary of the final report](https://lib.uct.ac.za/government-publications/articles/2023-08-08-online-intermediation-platforms-market-inquiry-final-report-and-decision); [ENSafrica](https://www.ensafrica.com/news/detail/7416/competition-commission-releases-long-awaited-); [The Citizen: Booking.com agrees to comply](https://citizen.co.za/business/booking-com-agrees-to-comply-with-competition-commissions-remedial-actions); [Daily Maverick, Aug 2024 settlement](https://www.dailymaverick.co.za/article/2024-08-13-toeing-the-line-booking-com-and-compcom-settle-on-inquiry-appeal.md).

## 4. Advertising standards: ARB Code of Advertising Practice

| # | Obligation | Who | Control in Diyneco | Status |
|---|---|---|---|---|
| 4.1 | Advertising must be readily identifiable as advertising; undisclosed paid promotion is a breach (ARB code and its social-media appendix; CPA s41). | D | Every featured or sponsored placement carries a visible "Sponsored" label, is stored as a paid campaign with its period, and can never put an unverified property in front of travellers (the projection is the only source, D99). | **E8** (promotions) |

Sources: [ARB Social Media appendix v2026-02](https://arb.org.za/code-file-downloads/Appendix_Social_Media_v2026-02.pdf); [Polity: influencers and the ARB](https://www.polity.org.za/article/compliance-with-advertising-standards-south-african-influencers-and-the-arb-2025-01-30).

## 5. Payments: National Payment System Act and PCI DSS

| # | Obligation | Who | Control in Diyneco | Status |
|---|---|---|---|---|
| 5.1 | **SARB Directive 1 of 2007** (payments to third persons): a business that accepts money from payers in order to pay it on to beneficiaries is a third-party payment provider and must register through a sponsoring bank with PASA (about 21 working days, no PASA fee). SARB published a draft replacement directive in November 2025; its status needs checking. | D, only if Diyneco collects travellers' money for properties | Launch model recommended in the plan (5.1): **pay at the property**, so Diyneco never holds travellers' money, and commission is invoiced to properties. Collecting online for properties waits for either a provider whose marketplace/split product makes the provider the TPPP, or Diyneco's own TPPP registration. The ledger never presents an internal balance as money in a bank. | **Owner + Attorney** (model); engine **E5/E6** |
| 5.2 | **PCI DSS v4.0.1**: a merchant that sends card payments to a provider's hosted page can self-assess with SAQ A, provided its own pages are protected against scripts that could tamper with the redirect (new eligibility criterion from 31 March 2025). | D (and P where it takes cards) | No card data is ever accepted or stored (D15, screening on every request); payments go to the provider's hosted page; the checkout page loads no third-party scripts and sends a strict Content-Security-Policy. | Card screening **Built**; checkout **E5** |

Sources: [SARB Directive 1 of 2007](https://www.resbank.co.za/content/dam/sarb/what-we-do/payments-and-settlements/regulation-oversight/D1_2007(ThirdParty).pdf); [PASA TPPP registration](https://authorisation.pasa.org.za/so-and-tppp/tppp-registration); [SARB draft authorisation framework, Nov 2025](https://www.resbank.co.za/content/dam/sarb/what-we-do/payments-and-settlements/pem/dialogues/2025/Authorisation%20Framework%20-%20%20for%20publication%20-%2014%20November%202025.pdf); [PCI SSC FAQ on SAQ A eligibility](https://blog.pcisecuritystandards.org/faq-clarifies-new-saq-a-eligibility-criteria-for-e-commerce-merchants).

## 6. Tax: VAT and records

| # | Obligation | Who | Control in Diyneco | Status |
|---|---|---|---|---|
| 6.1 | The property, not the platform, supplies the accommodation and accounts for its VAT (if a vendor). Commercial accommodation below R120 000 in 12 months is not an enterprise for VAT. The compulsory VAT threshold rises to R2.3 million from 1 April 2026. | P | Each property's VAT status, number and rate are its own (built since D69); prices are shown VAT-inclusive with the property's tax label; the property issues the tax invoice for the stay. | **Built** (hotel tax settings) / **E4** (booking invoices) |
| 6.2 | Diyneco's commission (and subscription) is Diyneco's own taxable supply to the property, invoiced by Diyneco. | D | Commission invoices go through the existing subscription invoicing (D78), as separate lines from software fees (brief section 13: accounted separately). | **E6** |
| 6.3 | 2026 Budget proposal: VAT on electronic services supplied through digital platforms would shift to the platform operator by default. Status not confirmed. | D | Monitor; the ledger already records who is the supplier of each line, so the liability can be moved. | **Attorney/tax practitioner** |
| 6.4 | Tax Administration Act s29: keep records for 5 years from the return (longer during objections). | D+P | Financial tables are append-only and never deleted (CLAUDE.md); retention schedule in section 12. | **Built** |

Sources: [SARS: who should register for VAT](https://www.sars.gov.za/businesses-and-employers/my-business-and-tax/register-for-vat/); [VATupdate on accommodation via platforms](https://www.vatupdate.com/2023/08/13/commercial-accommodation-arranged-via-apps-and-platforms/); [BDO on 2026 Budget VAT measures](https://www.bdo.global/en-gb/insights/tax/indirect-tax/south-africa-2026-budget-includes-vat-measures-affecting-sezs-and-digital-platform-operators); [SARS record keeping](https://www.sars.gov.za/businesses-and-employers/record-keeping/).

## 7. Accommodation and tourism rules (South Africa)

| # | Obligation | Who | Control in Diyneco | Status |
|---|---|---|---|---|
| 7.1 | **Immigration Act regulations, reg. 36**: hotels, lodges, guest houses and similar premises keep a register of guests (full names, a copy of the ID or passport, residence status, address; some sources add a signature) and keep it for 2 years. Industry has questioned how it fits POPIA. | P | The stay already holds the guest; the property can record ID numbers (D62, encrypted) and the hotel's guest retention must be at least 2 years (the default is 5). A check-in "guest register" view and an ID-copy upload for foreign guests are added to the merchant app. Marketplace bookings never ask travellers for ID copies online; the property collects them at check-in. | Partly **Built** (D62); **E4** (register view, minimum retention check) + **Attorney** |
| 7.2 | Municipal zoning, land-use consent and business licensing decide whether a guest house may operate at an address (rules differ per municipality, e.g. consent use in Johannesburg and George). | P | Verification asks for proof of authority to operate (`operating_authority`, optional nationally because municipal rules differ; reviewers may require it). Not represented as checked unless the check passed. | **Built** (E1) |
| 7.3 | Star grading by the Tourism Grading Council (National Grading System under s28 of the Tourism Act 2014) is applied for after opening; the sources found do not say it is compulsory. | P | Grading certificate is optional evidence; a grade is shown only when its certificate is accepted and in date. | **Built** (document kind) / **E3** (display) |
| 7.4 | Short-term rental rules: a draft national Code of Good Practice (March 2026) and municipal by-laws (e.g. Cape Town registration proposal) target home rentals. | D | The brief admits only commercial accommodation categories; private residential hosts cannot list. | **Built** (property categories, D85) |

Sources: [Immigration regulations, reg. 36 (Acts Online)](https://www.acts.co.za/immigration-act-2002/r413_36__keeping_of_register.php); [Travel News](https://www.travelnews.co.za/article/immigration-act-under-fire-again); [Western Cape: establishing tourism businesses](https://westerncape.gov.za/general-publication/how-establish-various-types-tourism-businesses?toc_page=2); [Tourism Act 2014](https://lawlibrary.org.za/akn/za/act/2014/3/eng@2014-04-07); [gov.za: draft code for short-term rentals](https://www.gov.za/news/media-statements/minister-patricia-de-lille-invites-public-comment-draft-code-good-practice).

## 8. Cybercrime and incident reporting

| # | Obligation | Who | Control | Status |
|---|---|---|---|---|
| 8.1 | Cybercrimes Act 19 of 2020 s54 (reporting by electronic communications service providers and financial institutions): sources disagree on whether it is in force, and it targets ECSPs and financial institutions. | Probably not D | Incident runbook records evidence preservation; revisit if Diyneco becomes a financial institution (payments). | **Attorney** |

Sources: [Baker McKenzie handbook](https://resourcehub.bakermckenzie.com/en/resources/global-data-and-cyber-handbook/emea/south-africa/topics/security-requirements-and-breach-notification); [Polity, Jan 2026](https://www.polity.org.za/article/data-breach-reporting-responsibilities-and-penalties-in-south-africa-what-businesses-need-to-know-2026-01-28).

## 9. Zimbabwe (first expansion market)

| # | Obligation | Who | Control | Status |
|---|---|---|---|---|
| 9.1 | Designated tourist facilities (accommodation) must register with the Zimbabwe Tourism Authority; operating unregistered is an offence. A new Tourism Act (No. 5 of 2026) reportedly replaces Chapter 14:20; ZTA set a registration deadline of 28 Feb 2026. | P | Verification requirements for `ZW` include the ZTA registration certificate as required (seeded as a draft with E1). | **Built** (draft requirement) + **Attorney** |
| 9.2 | Tourism levy of 2 % of the gross charge to the tourist (excluding taxes), added by the operator to the accommodation charge (SI 107 of 1996; amendments to confirm). | P | The pricing engine supports country-specific charges on top of the rate, shown separately; ZW gets a 2 % levy line when Zimbabwe opens. | **E2** + **Attorney** |
| 9.3 | Cyber and Data Protection Act [Chapter 12:07] and S.I. 155 of 2024: data controllers processing personal data commercially need a POTRAZ licence (form DP1, renewed yearly) and a certified Data Protection Officer; POTRAZ announced inspections from 1 Sept 2026. | D (and each ZW property) | Before Diyneco processes Zimbabwean guests' data: licence, DPO, and a transfer assessment (data stored outside Zimbabwe). Country stays closed in Admin > Countries until then. | **Owner** (before opening ZW) |

Sources: [Afriwise on the Tourism Act No. 5 of 2026](https://www.afriwise.com/blog/the-tourism-act-no-5-of-2026-a-closer-look-at-what-is-new-in-the-regulation-of-zimbabwes-tourism-industry); [ZTA registration](https://zimbabwetourism.net/registration-of-tourism-facilities-with-the-zimbabwe-tourism-authority-zta/); [ATTA, Feb 2026 deadline](https://atta.travel/resource/zimbabwe-sets-28-february-deadline-for-tourism-registration.html); [Safari Operators Association v ZTA (levy)](https://lawportalzim.co.zw/cases/civil/10/safari-operators-association-of-zimbabwe/zimbabwe-tourism-authority-and-minister-of-environment-and-tourism-and-commissioner-general-of-police); [DLA Piper on Zimbabwe's data regulations](https://www.dlapiperafrica.com/en/zimbabwe/insights/2024/A-Quick-Start-Guide-to-Zimbabwes-Data-Protection-Regulations); [MISA Zimbabwe](https://zimbabwe.misa.org/2025/03/14/navigating-the-data-protection-act-requirements-ensuring-compliance-for-zimbabwean-data-controllers).

## 10. Engineering standards adopted (not statutory claims)

- **Accessibility:** WCAG 2.2 AA as the target for the marketplace and portals (labels on every
  control, keyboard use, contrast, screen-reader text). No legal certification is claimed.
- **OWASP ASVS / API Top 10** as the review checklist per slice (security spec 04 already maps
  most controls).
- **No compliance or certification is claimed** anywhere in the product (brief section 17)
  until an assessment has actually been done.

## 11. Governance controls built into the platform

| Control | Where |
|---|---|
| Separation of hotel and platform accounts | D75 |
| Least-privilege platform roles: Super Admin, Operations, Verification Officer, Finance, Support, Content Moderator, Compliance, Auditor | D71, D99 |
| Step-up for sensitive actions; MFA for all platform accounts and senior hotel roles | D12, D19 |
| Two-person rule for financial adjustments | CLAUDE.md |
| Every verification decision attributed and kept in append-only history | D99 |
| Append-only financial tables, audit log of every sensitive action | CLAUDE.md, G-decisions |
| Sole Super Admin kept by a database trigger | D71 |

## 12. Retention schedule (proposed)

| Record | Keep | Then | Basis |
|---|---|---|---|
| Financial records (folios, payments, invoices, ledger) | 5 years after the tax period, longer while disputed | Archive; never edited | TAA s29 |
| Guest profile and stays | Hotel's setting, at least 2 years (reg. 36 register), default 5 | Anonymise (D59) | Immigration reg. 36, POPIA s14 |
| Verification documents and case history | While listed, plus 5 years after the last decision | Delete files, keep the decision record without the document | POPIA s14; evidence of the decision |
| Traveller accounts | Until deletion is requested; bookings' financial lines kept as above | De-identify | POPIA s14, s24 |
| Marketing consents | As long as marketing continues, plus 1 year | Delete | POPIA s69 proof of consent |
| Audit log | 7 years (security spec) | Archive | Security spec 04 |

## 13. Owner actions arising (summary)

1. Register Diyneco's Information Officer and publish a PAIA manual.
2. Choose the production data location and the POPIA s72 basis (the staging database is in Ireland).
3. Decide the payment model (pay-at-property first is recommended; online collection needs a TPPP route).
4. Have an attorney confirm: cancellation-policy wording under CPA s17, the property terms (no parity clauses), the verification document lists for ZA and ZW, and the Immigration reg. 36 approach.
5. Before opening Zimbabwe: POTRAZ data controller licence and DPO.

## 14. Southern Africa (all SADC member states)

Added 2026-12-13 at the owner's request ("cover all southern African countries"); D105.
Every SADC country now exists as a market (Admin > Markets). All except South Africa start
**closed**. Each has the seven launch checks, a draft document list and, where the research
found one, a draft levy. **Everything below is research from public sources, not legal
advice, and every draft must be confirmed with a local adviser before a market opens.**
Hotel signups (Admin > Countries) are a separate, owner-controlled switch and were not opened.

| Country | Data protection law (status found) | Tourism registration found | Levy seeded (draft) | Languages for the marketplace |
|---|---|---|---|---|
| South Africa (ZA) | POPIA, in force (sections 1–13) | TGCSA grading voluntary; municipal licensing | none (TOMSA is voluntary) | English, Afrikaans, isiZulu |
| Namibia (NA) | **No law in force**; Data Protection Bill pending (2025–26) | Namibia Tourism Board registration and grading (NTB Act 21 of 2000; GN 139/2004; star grading GN 204/2012) | 2 % of the amount charged, to NTB (GN 137/2004; campsites and caravan parks excluded) | English |
| Botswana (BW) | Data Protection Act 2024, in force 14 Jan 2025 | Tourist Enterprise Licence, category A (hotels, guest houses) or B (camps, lodges); grading within 12 months (Tourism Regulations S.I. 48/2010) | P10 per paying guest per night, Tourism Industry Training Fund (S.I. 79/2013) | English, Setswana |
| Zambia (ZM) | Data Protection Act 2021, in force | Tourism and Hospitality Licence, Zambia Tourism Agency (Act 13 of 2015, ss 25–27) | 1.5 % tourism levy on accommodation, remitted to ZRA by the 14th (S.I. 56/2016) | English |
| Zimbabwe (ZW) | Cyber and Data Protection Act; POTRAZ licence and DPO (section 9) | ZTA registration (section 9) | 2 % (section 9) | English |
| Mauritius (MU) | Data Protection Act 2017 | Tourism Authority licence; hotel classification | EUR 3 per tourist per night from 1 Oct 2025 (MRA); stored in EUR, so not applied to MUR prices until set in MUR | English, French |
| Seychelles (SC) | Not confirmed in this research | Not confirmed | **Not seeded**: the Tourism Environmental Sustainability Levy is per person per night with rates by establishment size (SCR 75–100 from 1 Jan 2026); the engine cannot express size tiers yet (gap) | English, French |
| Tanzania (TZ) | Not confirmed in this research | Tourism business licence (to confirm) | **Not seeded**: current Tourism Development Levy rates unconfirmed; Zanzibar charges USD 5 per occupied room per night (regional) | English, Swahili |
| Eswatini (SZ) | Data Protection Act 2022 | Not confirmed | none found | English, siSwati |
| Lesotho (LS) | Data Protection Act 2011 | Not confirmed (LTDC promotes tourism) | none found | English, Sesotho |
| Malawi (MW) | Sources conflict (draft vs enacted) | Not confirmed | none found | English |
| Mozambique (MZ) | **No law found** | Not confirmed | none found | Portuguese |
| Angola (AO) | A law exists (listed in 2025 sources; name not confirmed) | Not confirmed | none found | Portuguese |
| DR Congo (CD) | Not researched | Not researched | none | French |
| Madagascar (MG) | Not researched | Not researched | none | French, Malagasy |
| Comoros (KM) | Not researched | Not researched | none | French, Arabic |

Engineering consequences:
- The marketplace ships English first with Portuguese and French next (02-global-expansion 3.5).
- Levies with size tiers or category exclusions (Seychelles; Namibia's campsite exclusion)
  need the country-charge rules to gain conditions by property category and size: noted for
  E8. Until then the Namibia draft must not be confirmed for camp properties.
- Where a country has no data protection law in force (Namibia, Mozambique), POPIA-level
  protection still applies to what Diyneco processes, and the data location check must say why
  the chosen hosting is lawful.

Sources: [Namibia levy regulations GN 137/2004](https://namiblii.org/akn/na/act/gn/2004/137/eng@2017-11-15); [NTB Act regulations (LAC)](https://www.lac.org.na/laws/annoREG/Namibia%20Tourism%20Board%20Act%2021%20of%202000-Regulations%202004-137.pdf); [Botswana Tourism Regulations S.I. 48/2010](https://testelaws.botswanalaws.com/PDF/StatutesActpdf/2010Subsidiarypdf/TOURISM%20REGULATIONS,%20S.%20I.%20NO.%2048%20OF%202010.pdf); [S.I. 79/2013](https://testelaws.botswanalaws.com/PDF/StatutesActpdf/2013Subsidiarypdf/TOURISM%20(AMENDMENT)%20REGULATIONS,%20S.%20I.%20NO.%2079%20OF%202013.pdf); [Botswana tourist enterprise licence](https://gov.bw/tourism/application-tourist-enterprise-licence-tel); [Zambia Tourism Levy Regulations 2016](https://zambialii.org/akn/zm/act/si/2016/56/eng@2016-07-22/source); [Tourism and Hospitality Act 2015](https://zambialii.org/akn/zm/act/2015/13/eng@2015-08-14); [MRA tourist fee](https://mra.mu/index.php/eservices1/tourist-fee); [Seychelles levy update 2026](https://tourism.gov.sc/?p=8950); [Zanzibar hotel levy](https://www.zanrevenue.org/tax/hotel-levy); [MISA data protection in SADC](https://data.misa.org/api/files/1695922334946ebniq2j5xsr.pdf); [Biometric Update on Southern Africa laws](https://www.biometricupdate.com/202406/data-protection-laws-in-southern-africa-big-win-for-digital-rights-report); [Namibia bill status (The Brief)](https://thebrief.com.na/2025/08/namibias-data-protection-bill-to-be-tabled-in-september/).
