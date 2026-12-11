# Test fixtures: source and terms

**Source.** Except where noted below, these files are answers of INSEE's BDM
web service (https://api.insee.fr/series/BDM), saved on 11 December 2026:

- `series_cpi_last3.xml`: `data/SERIES_BDM/001763852?lastNObservations=3`
  (consumer price index, base 2015, excluding tobacco, a stopped series),
  whole.
- `series_two_and_unknown.xml`:
  `data/SERIES_BDM/001763852+999999999+011818543?lastNObservations=1` (the
  unknown idbank 999999999 is left out by INSEE), whole.
- `data_chomage.xml`:
  `data/CHOMAGE-TRIM-NATIONAL/T.CTTXC..FE.0.00-...?lastNObservations=2` (ILO
  unemployment rate, France), whole.
- `structure_chomage.xml`:
  `dataflow/FR1/CHOMAGE-TRIM-NATIONAL?references=datastructure`, whole.
- `structure_chomage_full.xml`:
  `dataflow/FR1/CHOMAGE-TRIM-NATIONAL?references=all`, **trimmed**: the
  category scheme is removed, the concept scheme keeps the concepts the data
  structure uses, and `CL_INDICATEUR`, `CL_AGE` and `CL_NATURE` keep a few
  codes each; re-indented.
- `dataflows.xml`: `dataflow/FR1/all`, **trimmed** to five dataflows.
- `codelist_periodicite.xml`: `codelist/FR1/CL_PERIODICITE`, whole.
- `error_no_results.xml` (`data/SERIES_BDM/999999999`, HTTP 404),
  `error_unknown_flow.xml` (`data/NO-SUCH-FLOW/all`, HTTP 500) and
  `error_key_parts.xml` (`data/CHOMAGE-TRIM-NATIONAL/T.CTTXC`, HTTP 400):
  three error answers, whole.

**Made-up file.** `series_made_up_frequencies.xml` copies the layout of an
idbank answer with invented series (idbanks 999000001 to 999000004):
bimonthly, half-yearly and annual periods, a missing value, rare attributes
and a series without observations. Its values are not INSEE statistics.

**Terms.** INSEE's terms of use for the BDM API (section 2, on
https://portail-api.insee.fr/catalog/api/eebab65a-9aef-4da5-bab6-5a9aefeda552)
allow reuse of the data, commercial reuse included, provided the data are kept
intact and the source is cited; INSEE's legal notice
(https://www.insee.fr/fr/information/2008466) puts its data under the Licence
Ouverte / Open Licence 2.0 (Etalab). Credit: Insee, BDM/SERIES_BDM and
BDM/CHOMAGE-TRIM-NATIONAL, extraction au 11/12/2026. The trimmed files keep
the remaining content unchanged. These files are not covered by the MIT
License of the code, and anyone reusing them must keep this acknowledgment.
