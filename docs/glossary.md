# Glossary

```{glossary}
BDM
  INSEE's Banque de données macro-économiques: the indices and time series
  published on insee.fr ("Indices et séries chronologiques").

idbank
  INSEE's nine-digit series identifier, such as `001763852`. It appears on
  every series page of insee.fr. See {py:meth}`~insee.InseeClient.series`.

dataflow
  A thematic group of series sharing one data structure, such as
  `CHOMAGE-TRIM-NATIONAL` or `IPC-2015`. `SERIES_BDM` is the dataflow behind
  the idbank query. See {py:meth}`~insee.InseeClient.dataflows`.

key
  The codes of a series' dimensions, joined by dots in the order of the data
  structure (`T.CTTXC.TAUX.FE.0.00-.POURCENT.CVS.FALSE`). In a query an empty
  part matches any code and `+` joins several. See
  {py:meth}`~insee.InseeClient.data`.

FREQ
  The frequency: `A` (annual), `S` (half-yearly), `T` (quarterly), `B`
  (bimonthly) or `M` (monthly). Periods read `2024`, `2024-S1`, `2024-Q1`,
  `2024-B1` and `2024-01`.

OBS_STATUS
  An observation's status: `A` normal, `E` estimated, `F` forecast, `N` not
  significant, `O` missing, `P` provisional, `Q` missing because it is covered
  by statistical secrecy, `R` revised, `SD` semi-final, `U` of low reliability.
  INSEE's list is `CL_OBS_STATUS`; see
  {py:meth}`~insee.InseeClient.codelist`.

OBS_QUAL
  An observation's quality: `DEF` final, `P` provisional, `SD` semi-final, `E`
  estimated, `F` forecast.

StructureSpecificData
  The SDMX-ML data format INSEE sends by default: each series is a `Series`
  element whose XML attributes are its dimensions and attributes, with one
  `Obs` element per observation.
```
