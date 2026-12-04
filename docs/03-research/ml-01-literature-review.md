# ML-01 Literature Review: AIS Data and Maritime Anomaly Detection

**Status:** Completed (closes the last open ML-01 deliverable, "Literature review notes written")  
**Date:** 2026-12-04  
**Track:** B (Vessel Behavior ML) — Kishakya  
**Milestone:** ML-01 (Domain Literature, AIS Schema & Telemetry Review)  
**Related:** [ML-02 Feature Specification](ml-02-feature-spec.md), [ML-03 Evaluation Protocol](ml-03-evaluation-protocol.md), [ML Research Proposal](vessel-behavior-ml.md), [Evidence Register](evidence-register.md)

> [!NOTE]
> **How the sources were checked.** Every reference in §8 was checked on 2026-12-04 against a
> publisher, repository or bibliographic index record (title, authors, venue and, where available,
> DOI). What this review says about each source is limited to what those records and the abstracts
> state. Where a full text was not read, no detailed result from it is quoted. Bibliographic details
> that could not be confirmed (for example, a DOI that differs between indexes) are left out rather
> than guessed.

---

## 1. Purpose and Scope

ML-01 had two parts. The data profiling part was completed on 2026-11-23 (`experiments/anomaly/ml01_profile_dataset.py`,
evidence claims `CLM-ANO-02` to `CLM-ANO-04`). This document is the second part: a review of the
literature that the Track B design draws on. It covers:

1. what AIS data is and why it is unreliable (§2);
2. the published surveys of maritime anomaly detection (§3);
3. the main families of detection methods (§4);
4. how anomaly detectors are evaluated when real anomalies are not labelled (§5);
5. explainability for operators (§6);
6. how the AegisMar Track B design relates to this literature, and what it does not cover (§7).

The review is deliberately scoped to the questions Track B had to decide. It is not an exhaustive survey.

---

## 2. AIS Data and Its Limits

**The standard.** AIS is specified by Recommendation ITU-R M.1371. Version M.1371-5 (02/2014) defines
the technical characteristics of a time-division multiple access system in the VHF maritime mobile band.
M.1371-5 has since been superseded by M.1371-6 (02/2026) [ITU-R]. The "not available" sentinel values
the AegisMar cleaner masks (for example SOG 102.3 kt and heading 511) are defined in the message
descriptions of this recommendation. Those field definitions were not re-read for this review; the
cleaner's handling is covered by automated tests (`CLM-ING-04`).

**The data source.** AegisMar uses NOAA Office for Coastal Management (MarineCadastre) nationwide AIS
daily files. From 2025 these are distributed as Zstandard-compressed (`.zst`) daily files, with
filename and field-name changes [NOAA-AIS-2025]. This matches the 2025 extracts the project ingests.

**Reliability.** AIS is not a trustworthy sensor by default:

- **Human error and equipment faults.** Harati-Mokhtari et al. analysed AIS data reliability and its
  human-error implications, and later work cites it for the finding that AIS data, especially
  manually entered fields, is often unreliable [Harati-Mokhtari 2007]. This is one reason AegisMar
  treats static fields (vessel type, name) as context only, never as a signal.
- **Errors, falsification and spoofing.** Iphar, Napoli and Ray proposed a methodological approach to
  detect data errors and falsifications in AIS messages for maritime situational awareness [Iphar 2015].
- **Gaps are not proof of intent.** Mazzarella et al. built an anomaly detector to identify
  *intentional* AIS on-off switching. It relies on the received signal strength indicator (RSSI) and
  learned normality models of reception [Mazzarella 2017]. Separating deliberate switch-off from
  ordinary reception loss therefore needs receiver-side information that the NOAA files do not provide.

**What AegisMar measured (ML-01).** The profiling found coarse reporting intervals: about 70 s for
moving and 180 s for stationary vessels. It also found two feed-wide reception silences on 2025-01-01,
during which no vessel at all was received (`CLM-ANO-02`, `CLM-ANO-03`). Together with the literature
above, this is why:

- ML-02 subtracts feed-wide outages before scoring a vessel's reporting gap (`unexplained_gap_s`).
- The project never labels a gap as deliberate (README §13, "No Unverifiable Dark-Vessel Guarantees").

---

## 3. Surveys of Maritime Anomaly Detection

| Survey | Coverage | Point relevant to AegisMar |
|---|---|---|
| Sidibé and Shu (2017) [Sidibé 2017] | AIS-based methods, 2011–2016 | Groups approaches into statistical, machine-learning and data-mining methods |
| Riveiro, Pallotta and Vespe (2018) [Riveiro 2018] | Maritime anomaly detection broadly | Organises the field into data, methods, systems and **user aspects**; detection is part of a human decision process |
| Tu et al. (2018) [Tu 2018] | AIS data for intelligent navigation | Treats anomaly detection alongside route estimation, collision prediction and path planning |
| Wolsing et al. (2022) [Wolsing 2022] | 44 AIS-track anomaly detection articles, 2007–2021 | Most work targets **route-deviation** anomalies in a confined region, and **no established dataset with labelled anomalies exists** |
| Stach et al. (2023) [Stach 2023] | Anomaly detection for Vessel Traffic Services (VTS) | Because VTS is safety-critical, decision-support recommendations must be **explainable and reliable**, and must meet real-time requirements |

Two observations from these surveys shaped Track B directly:

- **No labelled anomalies exist** [Wolsing 2022]. This is why ML-03 evaluates on injected synthetic faults (§5).
- **Explainability is an operational requirement**, not an extra [Riveiro 2018; Stach 2023] (§6).

---

## 4. Families of Detection Methods

### 4.1 Statistical models of normal motion
- **Kernel density models.** Ristic et al. built motion anomaly detectors from historical AIS data
  in ports and waterways using adaptive kernel density estimation, then applied them sequentially to
  incoming data [Ristic 2008].
- **Conformal anomaly detection.** Laxhammar and Falkman proposed the Sequential Hausdorff
  Nearest-Neighbour Conformal Anomaly Detector (SHNN-CAD). It learns online, needs little parameter
  tuning, and its conformal framing gives a principled way to control the alarm rate
  [Laxhammar 2014].

### 4.2 Traffic-pattern extraction with density-based clustering
- **DBSCAN.** DBSCAN grows clusters from points with enough neighbours inside a radius, and labels
  sparse points as noise [Ester 1996].
- **ST-DBSCAN.** ST-DBSCAN adds separate spatial and non-spatial (for example temporal) distance
  thresholds [Birant 2007].
- **TREAD.** TREAD (Traffic Route Extraction and Anomaly Detection) learns route patterns from raw AIS
  without labelled training data, and uses them for anomaly detection and route prediction. It was
  designed to cope with varying sensor coverage and time gaps [Pallotta 2013].
- **Distributed pattern extraction.** Kontopoulos, Varlamis and Tserpes distributed traffic-pattern
  extraction on Apache Spark and evaluated it on terrestrial AIS data [Kontopoulos 2021].

*Relevance:* AegisMar's Track A implements ST-DBSCAN (BallTree and H3). Track B uses its **noise
label** as baseline B0: the question "is this point in a sparse region?" is the density-based notion
of an outlier.

### 4.3 Generic unsupervised outlier detectors
- **LOF.** The Local Outlier Factor gives each object a *degree* of outlierness, relative to the
  density of its local neighbourhood [Breunig 2000].
- **Isolation Forest.** Isolation Forest isolates anomalies explicitly instead of profiling normal
  points. The authors report linear time complexity and favourable AUC against LOF and other methods
  on large datasets [Liu 2008].
- **Comparative benchmark.** Goldstein and Uchida compared 19 unsupervised anomaly detection
  algorithms on 10 datasets, including global and local anomaly behaviour and the effect of
  parameter settings [Goldstein 2016].

*Relevance:* these two are Track B's ML baselines, M1 (Isolation Forest) and M2 (LOF). Both are
available in scikit-learn, so no new dependency was needed.

### 4.4 Deep learning
- **Multi-task architecture.** Nguyen et al. proposed a multi-task deep learning architecture for AIS
  streams, covering trajectory reconstruction, anomaly detection and vessel type identification
  [Nguyen 2018].
- **GeoTrackNet.** GeoTrackNet, its anomaly detection component, learns a probabilistic
  representation of AIS tracks with a variational recurrent neural network. It then flags abnormal
  segments with a geographically dependent *a contrario* detection rule. It was evaluated on more
  than 4.2 million AIS messages [Nguyen 2021].

*Relevance:* these models need far more history than Track B has (two development days). That is
one reason ML-03 compares window-level kinematic rules against classical unsupervised baselines
rather than deep sequence models.

---

## 5. Evaluating Without Labelled Anomalies

**The problem.** No public AIS dataset labels real anomalies [Wolsing 2022]. A detector therefore
cannot be scored against real incidents.

**Synthetic injection.** A common answer in anomaly-detection benchmarking is to inject synthetic
anomalies of controlled types into real data. ADBench, for example, generates local, global,
dependency and cluster anomalies from a model of the normal data [Han 2022]. Track B follows the
same idea with **physically defined** AIS faults (ML-03 §4):

- speed spikes and position jumps;
- heading drift;
- reporting gaps with displaced reappearance.

**The limits of synthetic injection:** good detection of injected faults says nothing direct about
real incidents. Track B reports every result with that caveat.

**Metrics under class imbalance.** When positives are rare, ROC curves can look misleadingly good.
Precision–recall analysis is more informative [Saito 2015]. ML-03 therefore uses **PR-AUC** as the
primary metric and always reports it next to the prevalence, which is the PR-AUC of a random scorer.

**Correlated observations.** Windows from the same vessel are not independent. Bootstrap methods for
clustered data resample whole clusters, and Field and Welsh analyse when such bootstraps give
consistent variance estimates [Field 2007]. ML-03 resamples **vessels**, not windows.

**Multiple hypotheses.** ML-03 tests two hypotheses, so it uses Holm's sequentially rejective
procedure to control the family-wise error rate [Holm 1979].

---

## 6. Explainability for Operators

Riveiro et al. include user aspects as one of the four pillars of maritime anomaly detection
[Riveiro 2018]. Stach et al. argue that VTS decision support must be explainable and reliable
[Stach 2023]. In practice an alert is only useful if an operator can see *why* it was raised.

Track B's response:

- **R1 names a physical factor for every scored window.** Examples are `SPEED_DISCONTINUITY`,
  `LATERAL_DRIFT` and `REPORTING_GAP`. R1 calibrates each factor as a percentile of clean training
  traffic of the same motion state.
- **The `vessel_anomaly_v1` export adds the observed physical values** behind each factor, so the
  operator sees, for example, "25 kt speed–position mismatch" rather than only a score.
- **Isolation Forest and LOF give a score but no explanation of their own.** ML-03 therefore
  requires that at least 90% of M1's true alerts can be attributed to the correct factor.

---

## 7. How Track B Relates to This Literature

| Track B choice | Literature basis | Where |
|---|---|---|
| Window-level kinematic and data-integrity faults, not route deviation | Most published work targets route deviation in a confined region [Wolsing 2022]; kinematic faults suit a two-day dataset with no route history | ML-02, ML-03 §4 |
| Explainable rule scorer R1 with a named primary factor | Explainability as an operational requirement [Riveiro 2018; Stach 2023] | ML-03 §5.2; `rules.py` |
| Isolation Forest and LOF as ML baselines | [Liu 2008; Breunig 2000; Goldstein 2016] | `models.py` |
| ST-DBSCAN noise share as baseline B0 | [Ester 1996; Birant 2007]; density-based traffic modelling [Pallotta 2013] | `models.py`; Track A clustering |
| Reporting gaps net of feed-wide outages, never labelled as intentional | AIS unreliability [Harati-Mokhtari 2007; Iphar 2015]; intentional switch-off needs receiver data [Mazzarella 2017] | ML-02 G6/G7, F11 |
| Synthetic, physically defined fault injection | No labelled dataset [Wolsing 2022]; synthetic anomaly benchmarking [Han 2022] | ML-03 §4 |
| PR-AUC with prevalence as the primary metric | [Saito 2015] | ML-03 §6.1 |
| Vessel-level cluster bootstrap and Holm–Bonferroni | [Field 2007; Holm 1979] | ML-03 §8 |

**What the ML-05 evaluation added** (see the ML-05 results document on the ML-05 branches):

- On held-out vessels and days, the rule scorer R1 beat the density-noise baseline B0 by 0.415 F1, so H-ML1 is supported.
- Isolation Forest did not beat R1, so H-ML2 is not established.

This is consistent with the surveys' emphasis on explainable, physically grounded detection, but
only for the injected fault types tested.

**Gaps and possible future work.**

- **Real labelled incidents.** None are available; results cover injected faults only [Wolsing 2022].
- **Route-deviation anomalies.** Track B does not cover them. TREAD-style route models [Pallotta 2013]
  would need much more history than two days.
- **Calibrated alarm rates.** R1 raised many false alarms on stationary vessels. A conformal approach
  [Laxhammar 2014] or Track A's berth and stay-point masks could control this.
- **Intentional switch-off.** Detecting it would need RSSI or receiver-level data [Mazzarella 2017],
  which the NOAA files do not include.
- **Deep sequence models.** Models like GeoTrackNet [Nguyen 2021] become an option only with
  multi-week or multi-region data.

---

## 8. References

- **[Birant 2007]** D. Birant and A. Kut, "ST-DBSCAN: An algorithm for clustering spatial–temporal data," *Data & Knowledge Engineering*, 60(1), 208–221, 2007. doi:10.1016/j.datak.2006.01.013
- **[Breunig 2000]** M. M. Breunig, H.-P. Kriegel, R. T. Ng and J. Sander, "LOF: Identifying Density-Based Local Outliers," *Proc. ACM SIGMOD International Conference on Management of Data*, Dallas, TX, 93–104, 2000.
- **[Ester 1996]** M. Ester, H.-P. Kriegel, J. Sander and X. Xu, "A Density-Based Algorithm for Discovering Clusters in Large Spatial Databases with Noise," *Proc. KDD-96*, 226–231, 1996.
- **[Field 2007]** C. A. Field and A. H. Welsh, "Bootstrapping clustered data," *Journal of the Royal Statistical Society: Series B*, 69(3), 369–390, 2007. doi:10.1111/j.1467-9868.2007.00593.x
- **[Goldstein 2016]** M. Goldstein and S. Uchida, "A Comparative Evaluation of Unsupervised Anomaly Detection Algorithms for Multivariate Data," *PLoS ONE*, 11(4), e0152173, 2016. doi:10.1371/journal.pone.0152173
- **[Han 2022]** S. Han, X. Hu, H. Huang, M. Jiang and Y. Zhao, "ADBench: Anomaly Detection Benchmark," *Advances in Neural Information Processing Systems 35 (Datasets and Benchmarks Track)*, 2022. arXiv:2206.09426
- **[Harati-Mokhtari 2007]** A. Harati-Mokhtari, A. Wall, P. Brooks and J. Wang, "Automatic Identification System (AIS): Data Reliability and Human Error Implications," *Journal of Navigation*, 2007. doi:10.1017/S0373463307004298
- **[Holm 1979]** S. Holm, "A Simple Sequentially Rejective Multiple Test Procedure," *Scandinavian Journal of Statistics*, 6(2), 65–70, 1979.
- **[Iphar 2015]** C. Iphar, A. Napoli and C. Ray, "Detection of false AIS messages for the improvement of maritime situational awareness," *Proc. OCEANS'15 MTS/IEEE*, Washington, DC, 2015.
- **[ITU-R]** International Telecommunication Union, Recommendation ITU-R M.1371-5, "Technical characteristics for an automatic identification system using time division multiple access in the VHF maritime mobile frequency band," 02/2014 (superseded by M.1371-6, 02/2026).
- **[Kontopoulos 2021]** I. Kontopoulos, I. Varlamis and K. Tserpes, "A distributed framework for extracting maritime traffic patterns," *International Journal of Geographical Information Science*, 35(4), 767–792, 2021. doi:10.1080/13658816.2020.1792914
- **[Laxhammar 2014]** R. Laxhammar and G. Falkman, "Online Learning and Sequential Anomaly Detection in Trajectories," *IEEE Transactions on Pattern Analysis and Machine Intelligence*, 36(6), 1158–1173, 2014. doi:10.1109/TPAMI.2013.172
- **[Liu 2008]** F. T. Liu, K. M. Ting and Z.-H. Zhou, "Isolation Forest," *Proc. 8th IEEE International Conference on Data Mining (ICDM)*, Pisa, 413–422, 2008. doi:10.1109/ICDM.2008.17
- **[Mazzarella 2017]** F. Mazzarella, M. Vespe, A. Alessandrini, D. Tarchi, G. Aulicino and A. Vollero, "A novel anomaly detection approach to identify intentional AIS on-off switching," *Expert Systems with Applications*, 78, 110–123, 2017. doi:10.1016/j.eswa.2017.02.011
- **[Nguyen 2018]** D. Nguyen, R. Vadaine, G. Hajduch, R. Garello and R. Fablet, "A Multi-task Deep Learning Architecture for Maritime Surveillance using AIS Data Streams," 2018. arXiv:1806.03972
- **[Nguyen 2021]** D. Nguyen, R. Vadaine, G. Hajduch, R. Garello and R. Fablet, "GeoTrackNet — A Maritime Anomaly Detector using Probabilistic Neural Network Representation of AIS Tracks and A Contrario Detection," *IEEE Transactions on Intelligent Transportation Systems*, 2021. doi:10.1109/TITS.2021.3055614 (arXiv:1912.00682)
- **[NOAA-AIS-2025]** NOAA Office for Coastal Management, "Nationwide Automatic Identification System 2025," NOAA InPort item 77594; data at MarineCadastre.gov.
- **[Pallotta 2013]** G. Pallotta, M. Vespe and K. Bryan, "Vessel Pattern Knowledge Discovery from AIS Data: A Framework for Anomaly Detection and Route Prediction," *Entropy*, 15(6), 2218–2245, 2013. doi:10.3390/e15062218
- **[Riveiro 2018]** M. Riveiro, G. Pallotta and M. Vespe, "Maritime anomaly detection: A review," *Wiley Interdisciplinary Reviews: Data Mining and Knowledge Discovery*, 8(5), e1266, 2018.
- **[Ristic 2008]** B. Ristic, B. La Scala, M. Morelande and N. Gordon, "Statistical analysis of motion patterns in AIS data: Anomaly detection and motion prediction," *Proc. 11th International Conference on Information Fusion (FUSION)*, Cologne, 2008.
- **[Saito 2015]** T. Saito and M. Rehmsmeier, "The Precision-Recall Plot Is More Informative than the ROC Plot When Evaluating Binary Classifiers on Imbalanced Datasets," *PLoS ONE*, 10(3), e0118432, 2015. doi:10.1371/journal.pone.0118432
- **[Sidibé 2017]** A. Sidibé and G. Shu, "Study of Automatic Anomalous Behaviour Detection Techniques for Maritime Vessels," *Journal of Navigation*, 70(4), 847–858, 2017. doi:10.1017/S0373463317000066
- **[Stach 2023]** T. Stach, Y. Kinkel, M. Constapel and H.-C. Burmeister, "Maritime Anomaly Detection for Vessel Traffic Services: A Survey," *Journal of Marine Science and Engineering*, 11(6), 1174, 2023. doi:10.3390/jmse11061174
- **[Tu 2018]** E. Tu, G. Zhang, L. Rachmawati, E. Rajabally and G.-B. Huang, "Exploiting AIS Data for Intelligent Maritime Navigation: A Comprehensive Survey From Data to Methodology," *IEEE Transactions on Intelligent Transportation Systems*, 19(5), 1559–1582, 2018.
- **[Wolsing 2022]** K. Wolsing, L. Roepert, J. Bauer and K. Wehrle, "Anomaly Detection in Maritime AIS Tracks: A Review of Recent Approaches," *Journal of Marine Science and Engineering*, 10(1), 112, 2022. doi:10.3390/jmse10010112

---

## 9. Version History

| Version | Date | Change |
|---|---|---|
| 1.0 | 2026-12-04 | First version: AIS data limits, five surveys, four method families, evaluation without labels, explainability, and the mapping to Track B design choices. All references checked against bibliographic records on this date. |
