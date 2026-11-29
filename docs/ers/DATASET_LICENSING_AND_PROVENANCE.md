# Dataset clearance register

28 November 2026 · Unified SDK 0.2.1 · Locally tested implementation `8dd4e94535641309509d48bfd89ccbc540e60aff` · Upstream base `97496b753f877c212f7f05d6a72092e1b98231d1`.

The machine-readable catalog is in `eon_ers.evaluation.dataset`. Its commercial flag records EON approval for use. A public listing alone does not establish participant consent or distribution rights for the proposed SDK.

| Candidate | Source and scope | EON decision and missing evidence |
| --- | --- | --- |
| AffectNet | More than one million web images were collected. Roughly 440,000 received manual annotations. [Research group](https://mohammadmahoor.com/pages/databases/affectnet/) | The published [AffectNet Academic Use License](https://mohammadmahoor.com/wp-content/uploads/2023/03/AffectNet-Agreement-v2-30Mar2023.pdf) limits permitted use to noncommercial research and education and restricts onward distribution. OEM model training and distribution require a separate applicable grant. Corpus and commercial approval absent. |
| RAF-DB | Facial expression benchmark in the existing registry. [Publisher access page](http://www.whdeng.cn/RAF/model1.html) | Publisher page could not be retrieved during this review. Verify current terms, consent, counts, labeling and redistribution directly before acquisition. |
| RAVDESS | 7,356 files from 24 actors performing North American English speech or song. Multiple modalities can contain the same performance. [Publisher record](https://zenodo.org/records/1188976) | Public CC BY-NC-SA 4.0 release. Publisher offers separate commercial terms. No commercial grant acquired. Keep the same actor and performance in one split. |
| CREMA-D | 7,442 clips from 91 actors aged 20–74. Twelve scripted sentences and six acted emotions, with listener judgments. [Dataset and license](https://github.com/CheyneyComputerScience/CREMA-D) | Database is ODbL 1.0 and contents are DbCL 1.0. Verify intended redistribution, attribution and participant rights for the OEM use case. Commercial approval is pending. |
| FER2013 | Source catalog entry for facial-expression images | Acquisition rights, participant identifiers, commercial permission and independent split evidence unverified. |

No candidate was imported. Archive digest, annotation quality on the actual files, consent evidence, demographic coverage and duplicate-content checks remain pending for each release. Acted, scripted and web-selected expressions have distribution limitations for deployment on a moving robot. Obtain an independent target-condition evaluation set with permission for that use.
