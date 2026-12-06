# Technical Writeup: Eksplorasi Lanjutan Ekosistem DBLP (2015–2025 & Makro XML 1970–2025)

Dokumen ini menyajikan penjelasan teknis mendalam—mencakup **desain algoritma, struktur kode, optimasi komputasi, formulasi matematis, serta interpretasi empiris**—untuk 5 modul analisis lanjutan yang dibangun di luar spesifikasi inti proyek IF4041 (*Task 1–6 & Bagian E*).

Seluruh modul dirancang **modular, deterministik, hemat memori**, dan hanya menggunakan pustaka inti di `requirements.txt` (`pandas`, `numpy`, `scipy`, `scikit-learn`, `mlxtend`, `matplotlib`, `lxml`) tanpa memerlukan instalasi dependensi tambahan.

---

## 0. Arsitektur Keseluruhan & Reproducibility

```mermaid
flowchart TB
    subgraph Data["Sumber Data"]
        PQ["data/processed/dblp_2015_2025_clean.parquet<br/>2.000.757 paper · 1,82M author · 8.780 venue"]
        TX["data/processed/tx_author_based.parquet<br/>1.822.489 transaksi author"]
        R5["tables/task5_association_rules_01pct.csv<br/>730 rules · min_sup=0.1%, min_conf=50%"]
        XML["data/raw/dblp.xml.gz<br/>1,04 GiB · 13,13M record XML"]
    end

    subgraph Modules["5 Modul Analisis Lanjutan (src/)"]
        M1["src/topic_burst.py<br/>NLP Burst, Paradigm Waves,<br/>Spillover & Semantic Drift"]
        M2["src/sequential_migration.py<br/>Cross-Year Sequences,<br/>Markov & Workshop Pipeline"]
        M3["src/coauthorship_scientometrics.py<br/>Hyper-Authorship, First/Last Role,<br/>Lotka, Gini & Retention"]
        M4["src/advanced_fpm.py<br/>Kulczynski/IR, FPMax,<br/>Negative Rules & 2D Venue Map"]
        M5["src/xml_macro_analysis.py<br/>Single-Pass Streaming:<br/>1970–2025, arXiv, Pages & DOI"]
    end

    PQ --> M1 & M2 & M3
    TX & R5 --> M4
    XML --> M5
    M1 & M2 & M3 & M4 & M5 --> OUT["tables/*.csv (20 tabel)<br/>outputs/figures/09a–13b.(png|pdf)<br/>reports/presentasi.typ -> presentasi.pdf (62 hal.)"]
```

### Cara Reproduksi Penuh
```bash
source .venv/bin/activate
python -m src.topic_burst                     # Modul 1: Burst, Waves, Spillover
python -m src.topic_burst --drift-only        # Modul 1b: Semantic Drift & Keyword Rules
python -m src.sequential_migration            # Modul 2: Sequential & Markov
python -m src.coauthorship_scientometrics     # Modul 3: Team Size, Roles, Lotka, Gini
python -m src.advanced_fpm                    # Modul 4: Kulczynski/IR, FPMax, Negative, 2D Map
python -m src.xml_macro_analysis              # Modul 5: Single-Pass Raw XML (1970-2025)
typst compile --root . reports/presentasi.typ reports/presentasi.pdf
```

---

## 1. Modul 1 — NLP Topic Burst, Paradigm Waves, GenAI Spillover & Semantic Drift

- **Kode sumber**: [src/topic_burst.py](file:///Users/macintoshhd/Documents/School/IF4140-Penambangan%20Data/DBLP-Mining_IF4041/src/topic_burst.py)
- **Output utama**: [09a](file:///Users/macintoshhd/Documents/School/IF4140-Penambangan%20Data/DBLP-Mining_IF4041/outputs/figures/09a_topic_burst_paradigm_waves.png), [09b](file:///Users/macintoshhd/Documents/School/IF4140-Penambangan%20Data/DBLP-Mining_IF4041/outputs/figures/09b_topic_burst_rising_vs_declining.png), [09c](file:///Users/macintoshhd/Documents/School/IF4140-Penambangan%20Data/DBLP-Mining_IF4041/outputs/figures/09c_topic_burst_venue_llm_spillover.png), dan 8 file `tables/topic_burst_*.csv`.

### 1.1 Penjelasan Kode & Keputusan Desain

1. **Column Projection (`pd.read_parquet(..., columns=["title", "year", "venue"])`)**
   Hanya membaca 3 kolom yang dibutuhkan dari Parquet sehingga penggunaan RAM tetap rendah (~350 MB untuk 2 juta baris).

2. **Unsupervised Bigram Burst Discovery (`run_unsupervised_burst_discovery`)**
   - Setiap judul ditokenisasi dengan regex `TOKEN_RE = re.compile(r"[a-z][a-z0-9]+")`.
   - **Desain stopword dua lapis**: Berbeda dari stopword NLP standar yang sering menghapus kata seperti `learning`, `language`, atau `large`, fungsi ini menggunakan `BIGRAM_STOPWORDS` yang *hanya* memuat kata fungsi (`of`, `for`, `using`, `based`, dll.) serta `BOILERPLATE_BIGRAMS` yang *hanya* membuang frasa struktural non-topik (`case study`, `real time`, `state art`, `performance evaluation`). Dengan demikian, frasa ilmiah penting seperti `large language`, `federated learning`, `diffusion models`, dan `wireless sensor` ditemukan murni secara *data-driven*.
   - **Document Frequency (DF) per judul**: Bigram dalam satu judul dimasukkan ke `seen_bigrams = set()` sebelum ditambahkan ke `bigram_year_df[bg][yr] += 1`. Ini mencegah judul yang mengulang kata yang sama dihitung ganda.
   - **Metrik Burst**: Untuk setiap bigram dengan total kemunculan $\ge 1.500$, dihitung pangsa tahunan $s_y = \frac{\text{DF}_y}{N_y} \times 100\%$, rata-rata periode awal $\bar{s}_{\text{early}}$ (2015–2017), dan rata-rata akhir $\bar{s}_{\text{late}}$ (2023–2025):
     $$\text{fold\_change} = \frac{\bar{s}_{\text{late}} + \varepsilon}{\bar{s}_{\text{early}} + \varepsilon} \quad (\varepsilon = 0{,}002\%)$$
     $$\Delta s = \bar{s}_{\text{late}} - \bar{s}_{\text{early}}, \qquad \text{burst\_score} = \Delta s \cdot \log_2(\text{fold\_change})$$
     Penambahan smoothing $\varepsilon = 0{,}002\%$ (~3–4 paper/tahun) mencegah pembagian nol bagi istilah baru (seperti `large language` yang bernilai `0,00%` di 2015–2017), sedangkan perkalian $\Delta s \cdot \log_2(\text{fold\_change})$ menyeimbangkan lonjakan relatif tinggi dengan skala volume absolut yang nyata.
   - **Zeitgeist per Tahun**: Untuk menemukan istilah paling ikonik yang memuncak di tiap tahun $y$, digunakan skor $z_{\text{peak}} \cdot \log_{10}(\text{total\_papers})$, dengan $z_{\text{peak}} = \frac{\max_t s_t - \mu_s}{\sigma_s}$.

3. **Curated Paradigm Waves (`run_paradigm_waves`) & Cross-Venue Spillover (`run_venue_spillover`)**
   - Menggunakan 13 pola regex dengan batas kata (`\b...\b`) sehingga variasi seperti `llm`/`llms`/`large language model` digabung tanpa *double counting* per judul.
   - **Venue Family Mapping (`VENUE_FAMILY_MAP`)**: Di DBLP, konferensi NLP utama dipecah ke beberapa volume (`ACL (1)`, `ACL (2)`, `ACL (Findings)`, `ACL/IJCNLP (1)`, dll.). Pemetaan eksplisit menyatukan track-track tersebut agar persentase spillover `ACL` dan `EMNLP` tidak terdistorsi.
   - **Handling Missing Indexation**: Pada heatmap `09c`, sel bernilai `NaN` (seperti `EMBC` dan `IGARSS` tahun 2025 yang memang belum terindeks di snapshot XML) dirender menggunakan `np.ma.masked_invalid` dengan warna abu-abu netral dan label `—`, bukan diisi `0,0%` yang menyesatkan.

4. **TF-IDF Cosine Semantic Drift & Hybrid Keyword–Venue Rules (`run_semantic_drift_and_keyword_rules`)**
   - Seluruh judul tiap konferensi pada periode `2015–2017` digabung menjadi satu *pseudo-document* $d_{\text{early}}$, dan `2023–2025` menjadi $d_{\text{late}}$.
   - `TfidfVectorizer(ngram_range=(1, 2), max_features=15000)` mengubah keduanya menjadi vektor bobot TF-IDF, lalu dihitung:
     $$\text{Semantic Drift}(v) = 1 - \cos\big(\mathbf{x}_{v,\text{early}},\, \mathbf{x}_{v,\text{late}}\big)$$
   - Untuk *Hybrid Keyword → Venue Rules*, dihitung $\text{Conf}(k \to v) = P(v \mid k)$ dan $\text{Lift}(k \to v) = \frac{P(v \mid k)}{P(v)}$.

### 1.2 Interpretasi Hasil
- **Pergantian Paradigma Tercepat dalam Satu Dekade**: *LLM & Foundation Models* melonjak dari nyaris `0%` (2015–2021) menjadi **8,67%** dari *seluruh* paper konferensi CS pada 2025 (hampir 1 dari 11 paper CS). Sementara itu, *Deep Learning* (secara eksplisit di judul) memuncak pada 2020 (`3,78%`) lalu turun karena sudah menjadi standar implisit, dan *GAN* memuncak di 2022 (`0,74%`) sebelum disalip *Diffusion Models* (`1,00%` di 2025).
- **Kejutan Spillover Lintas Sub-Bidang**: Di 2025, proporsi paper bertopik LLM/GenAI di `ICSE` (*Software Engineering*, **24,1%**) dan `SIGIR` (*Information Retrieval*, **22,6%**) bahkan **melampaui** konferensi inti ML (`ICLR` 21,3%, `NeurIPS` 18,0%, `ICML` 17,1%). Ini membuktikan bahwa LLM tidak hanya mengubah riset AI teoretis, melainkan merombak agenda riset terapan (generasi kode, pengujian perangkat lunak, *retrieval-augmented search*).
- **Semantic Drift**: `EMNLP` (`0,585`), `ACL` (`0,555`), `WWW` (`0,443`), dan `ICSE` (`0,383`) mengalami pergeseran kosakata paling tajam dalam 10 tahun, kontras dengan `IGARSS` (`0,080`) dan `EMBC` (`0,096`) yang fokus domain fisiknya jauh lebih stabil.
- **Kaitan dengan Tugas Inti**: Lonjakan topik lintas-bidang ini langsung menjelaskan *mengapa* jumlah aturan asosiasi tahunan di Bagian E meledak >14× (`15 → 212` rules pada `0,05%`) di periode 2024–2025.

---

## 2. Modul 2 — Sequential Pattern Mining, Markov Transitions & Workshop-to-Main Pipeline

- **Kode sumber**: [src/sequential_migration.py](file:///Users/macintoshhd/Documents/School/IF4140-Penambangan%20Data/DBLP-Mining_IF4041/src/sequential_migration.py)
- **Output utama**: [10](file:///Users/macintoshhd/Documents/School/IF4140-Penambangan%20Data/DBLP-Mining_IF4041/outputs/figures/10_sequential_migration_markov.png) dan `tables/seq_*.csv`.

### 2.1 Penjelasan Kode & Keputusan Desain

1. **Deduplikasi & Filter Multi-Tahun**
   Dataset di-`explode` pada kolom `authors`, dinormalisasi pada keluarga venue (`ACL (1)` → `ACL`, `ECCV (1..n)` → `ECCV`), lalu dideduplikasi per `(author, year, venue_norm)`. Hanya peneliti dengan $\ge 2$ tahun aktif berbeda (`773.438` dari `1.822.489` peneliti) yang masuk ke analisis urutan.

2. **Pemindaian Kronologis $O(n)$ Berbasis Array NumPy**
   Alih-alih memanggil `df.groupby("author").apply(...)` yang lambat pada 773K grup, tabel diurutkan berdasarkan `["author", "year"]` lalu diekstrak ke tiga array NumPy (`authors_arr`, `years_arr`, `venues_arr`). Satu loop pointer `while idx < n_rows` memproses tiap peneliti secara kontigu dalam hitungan detik.

3. **Tiga Analisis Berurutan dalam Satu Pass**
   - **Markov Transition Matrix (`markov_counts`)**: Untuk pasangan tahun aktif berurutan $(y_i, y_{i+1})$ dengan selisih $y_{i+1} - y_i \le 2$ (toleransi 2 tahun penting agar konferensi *biennial* seperti `ICCV` dan `ECCV` tetap tertangkap), dihitung probabilitas transisi baris-ternormalisasi:
     $$P(v_{\text{next}} \mid v_{\text{origin}}) = \frac{\text{count}(v_{\text{origin}} \to v_{\text{next}})}{\sum_{u \in \mathcal{F}} \text{count}(v_{\text{origin}} \to u)}$$
   - **Strict 2-Step Sequential Patterns & Directionality**: Untuk pasangan konferensi berbeda $(v_1, v_2)$, dihitung berapa peneliti yang pertama kali muncul di $v_1$ sebelum kemunculan terakhirnya di $v_2$ ($\text{first\_year}(v_1) < \text{last\_year}(v_2)$). Rasio arah asimetris didefinisikan sebagai:
     $$\text{Directionality}(v_1 \to v_2) = \frac{N(v_1 \to v_2)}{N(v_1 \to v_2) + N(v_2 \to v_1)} \times 100\%$$
   - **Workshop/Findings → Main Track Graduation**: Membedakan *strict graduation* (`ws_first_year < main_first_year`, yaitu penulis masuk workshop/findings terlebih dahulu sebelum tembus main track) dari *any main track participation* (pernah masuk main track kapan saja).

### 2.2 Interpretasi Hasil
- **Daya Tarik Gravitasi `NeurIPS` dan `ICLR`**: Pola berarah `NeurIPS -> ICLR` memiliki asimetri **60,2%** (`12.572` vs `8.303` peneliti) dan `IJCAI -> AAAI` sebesar **56,3%**. Ini menangkap gelombang historis peneliti senior `NeurIPS`/`ICML` yang kemudian mengadopsi `ICLR` (yang baru berdiri dan tumbuh eksponensial sejak 2017–2018).
- **Matriks Markov Mengungkap "Dinding" vs "Jembatan" Sub-Bidang**: Konferensi telekomunikasi (`ICC`–`GLOBECOM`: 37–40% tetap di duopol) dan robotika (`ICRA`–`IROS`: 27–32%) sangat tertutup secara transisi, sementara `CVPR`, `ACL`, dan `EMNLP` secara konsisten menyumbang 12–14% transisi tahun berikutnya menuju `NeurIPS`.
- **Inkubator Karier**: `ICSE Companion` (**14,0%**), `AAAI Workshops` (**13,8%**), `CHI Extended Abstracts` (**12,5%**), dan `CVPR Workshops` (**11,2%**) berfungsi sebagai pintu masuk nyata bagi peneliti muda sebelum berhasil menembus *main track*. Pada NLP, `ACL/EMNLP Findings` memiliki irisan sangat erat (**41,8–43,4%** penulisnya juga menerbitkan di *main track*).

---

## 3. Modul 3 — Co-Authorship Dynamics, First/Last Author Roles & Scientometrics

- **Kode sumber**: [src/coauthorship_scientometrics.py](file:///Users/macintoshhd/Documents/School/IF4140-Penambangan%20Data/DBLP-Mining_IF4041/src/coauthorship_scientometrics.py)
- **Output utama**: [11a](file:///Users/macintoshhd/Documents/School/IF4140-Penambangan%20Data/DBLP-Mining_IF4041/outputs/figures/11a_team_size_and_author_roles.png), [11b](file:///Users/macintoshhd/Documents/School/IF4140-Penambangan%20Data/DBLP-Mining_IF4041/outputs/figures/11b_lotka_gini_retention.png), dan `tables/sci_*.csv`.

### 3.1 Penjelasan Kode & Keputusan Desain

1. **Hyper-Authorship (`run_team_size_evolution`)**
   Menghitung panjang daftar penulis `df["authors"].map(len)` secara vektorisasi, lalu mengagregasi `mean`, `median`, `P95`, dan proporsi tim besar ($\ge 10$ penulis) per tahun untuk keseluruhan DBLP dan 5 klaster sub-bidang (`ML/AI`, `Vision`, `Robotics`, `Networking`, `Theory`).

2. **First-Author vs Last-Author Dynamics (`run_first_vs_last_author`)**
   - Difilter pada makalah multi-penulis (`len(authors) >= 2`) agar `authors[0]` (*lead/student*) dan `authors[-1]` (*senior/PI* menurut konvensi CS) benar-benar berbeda.
   - **Pelacakan Kohort Longitudinal**: Dibentuk himpunan `early_first_only = early_first - early_last` (peneliti yang di 2015–2017 *hanya* pernah menjadi penulis pertama, belum pernah menjadi penulis terakhir — proksi kuat mahasiswa doktoral/master awal). Lalu dihitung irisan kohort ini dengan peneliti aktif di 2022–2025 (`still_active_late`) dan berapa persen di antaranya yang sudah naik peran menjadi *last author* (`became_last_late`).

3. **Hukum Lotka, Koefisien Gini & Retensi Komunitas (`run_lotka_and_venue_scientometrics`)**
   - **Hukum Lotka**: Distribusi jumlah peneliti $f(k)$ yang menerbitkan tepat $k$ paper dimodelkan sebagai $f(k) \propto k^{-\alpha}$. Estimasi $\alpha$ dilakukan lewat regresi linear *log-log* (`np.polyfit(log10(k), log10(f(k)), 1)`) pada rentang stabil $k \in [1, 50]$ agar tidak terganggu *noise* ekor ekstrem ($k > 100$).
   - **Koefisien Gini Eksak (`_gini`)**: Untuk vektor produktivitas terurut $x_1 \le x_2 \le \dots \le x_n$ dalam satu konferensi:
     $$G = \frac{2 \sum_{i=1}^{n} i \cdot x_i}{n \sum_{i=1}^{n} x_i} - \frac{n + 1}{n}$$
     Implementasi ini berjalan dalam $O(n \log n)$ tanpa membangun matriks selisih berpasangan $O(n^2)$.
   - **Retensi**: Didefinisikan sebagai persentase peneliti di sebuah konferensi yang kembali menerbitkan pada $\ge 2$ tahun berbeda (`retention_2plus_yrs_pct = 100 - one_hit_wonder_pct`).

### 3.2 Interpretasi Hasil
- **Divergensi Skala Tim (*Hyper-Authorship*)**: Antara 2015 dan 2025, rata-rata ukuran tim di *Vision* (`3,73 → 6,07`, **+63%**) dan *ML/AI* (`3,24 → 5,65`, **+74%**) melonjak tajam karena kebutuhan komputasi skala besar, kurasi dataset raksasa, dan kolaborasi lab industri–akademik. Sebaliknya, *Theoretical CS* (`STOC/FOCS/SODA`: `2,83 → 3,27`) tetap didominasi tim kecil berbasis pembuktian matematis.
- **Siklus Karier Akademik**: *Last authors* (PI) menerbitkan **66% lebih banyak paper** (`3,74` vs `2,25`) lintas lebih banyak konferensi (`P95 = 9` vs `5` venue). Dari `218.251` *first-only authors* (2015–2017), **27,3%** tetap aktif menerbitkan di 2022–2025 (tingginya *attrition* mencerminkan lulusan S2/S3 yang masuk industri), dan **56,7%** dari mereka yang bertahan berhasil bertransisi menjadi *Last-Author (PI)*.
- **Validasi Empiris Hukum Lotka & Struktur Komunitas**: Eksponen *power-law* global **$\alpha = 1,926$** sangat dekat dengan hukum klasik Lotka ($\alpha = 2,00$), dengan **51,41%** peneliti hanya menerbitkan 1 paper. Di level konferensi, terdapat korelasi positif antara retensi dan Gini: `CVPR` (retensi 36,2%, Gini 0,503) dan `CDC` (36,0%, Gini 0,496) digerakkan oleh komunitas inti yang sangat setia (Top 1% penulis menyumbang 12,8–14,1% paper), sedangkan `IJCNN` (81,7% *one-hit wonder*, Gini 0,300) bersifat jauh lebih transien.

---

## 4. Modul 4 — Advanced Pattern Mining & 2D CS Venue Landscape Map

- **Kode sumber**: [src/advanced_fpm.py](file:///Users/macintoshhd/Documents/School/IF4140-Penambangan%20Data/DBLP-Mining_IF4041/src/advanced_fpm.py)
- **Output utama**: [12a](file:///Users/macintoshhd/Documents/School/IF4140-Penambangan%20Data/DBLP-Mining_IF4041/outputs/figures/12a_null_invariant_and_compression.png), [12b](file:///Users/macintoshhd/Documents/School/IF4140-Penambangan%20Data/DBLP-Mining_IF4041/outputs/figures/12b_venue_landscape_2d_map.png), dan `tables/adv_*.csv`.

### 4.1 Penjelasan Kode & Keputusan Desain

1. **Null-Invariant Interestingness Measures (`run_null_invariant_metrics`)**
   Pada basis data transaksi DBLP yang sangat *sparse* ($N = 1,82$ juta transaksi, sebagian besar adalah *null transactions* yang tidak memuat $A$ maupun $B$), metrik **Lift** dapat membengkak secara artifisial ketika $N$ sangat besar. Karena itu seluruh 730 aturan Task 5 (`0,1%`) diperkaya dengan 4 metrik tambahan berbasis `sup_a`, `sup_b`, `sup_ab`:
   $$\text{Kulczynski}(A, B) = \frac{1}{2}\big(P(B \mid A) + P(A \mid B)\big), \qquad \text{IR}(A, B) = \frac{|P(A) - P(B)|}{P(A) + P(B) - P(A \cup B)}$$
   $$\text{All-Conf}(A, B) = \frac{P(A \cup B)}{\max(P(A), P(B))}, \qquad \text{Conviction}(A \to B) = \frac{1 - P(B)}{1 - P(B \mid A)}$$
   *Kulczynski* dan *All-Confidence* bersifat **null-invariant** (nilainya tidak berubah berapa pun jumlah transaksi kosong $N$ ditambahkan), sedangkan *Imbalance Ratio (IR)* mengukur ketimpangan ukuran antara anteseden dan konsekuen ($0 =$ simetris sempurna, $1 =$ sangat timpang).

2. **Closed & Maximal Frequent Itemsets (`run_closed_maximal_compression`)**
   - Membangun matriks sparse `csr_matrix` (`1.822.489 × 534`) lewat *exact lossless column pruning* (`min_count = ceil(0.001 * N) = 1.823`).
   - **Closed Itemsets**: Untuk setiap *frequent itemset* berukuran $k$, dicek apakah ada superset berukuran $k+1$ yang memiliki nilai `support` identik (`abs(sup_val - sup) < 1e-12`). Jika tidak ada, itemset tersebut *closed*.
   - **Maximal Itemsets**: Dijalankan langsung menggunakan `mlxtend.frequent_patterns.fpmax(..., min_support=0.001)` pada DataFrame sparse identik.

3. **Negative Association Rules (`run_negative_rules_and_venue_embeddings`)**
   - Matriks ko-okurensi eksak dihitung dalam satu operasi aljabar linear sparse: $C = M^\top M$, di mana $C_{ij}$ adalah jumlah tepat peneliti yang menerbitkan di venue $i$ sekaligus venue $j$, dan diagonal $C_{ii}$ adalah jumlah penulis unik venue $i$.
   - Untuk seluruh pasangan di Top 50 venue dengan ekspektasi independen $E_{ij} = \frac{C_{ii} C_{jj}}{N} \ge 150$, pasangan dengan $\text{Lift}_{ij} = C_{ij} / E_{ij} < 0{,}25$ diekstrak sebagai **Negative Association Rules (Subfield Silos)** lengkap dengan koefisien korelasi $\phi$.

4. **Venue Embeddings (PPMI + TruncatedSVD + t-SNE) & Next-Venue Recommender**
   - Dari matriks ko-okurensi $C$ (Top 80 venue), dibentuk matriks **Positive Pointwise Mutual Information (PPMI)**:
     $$\text{PPMI}(i, j) = \max\!\left(0,\; \log_2 \frac{C_{ij} \cdot N}{C_{ii} \cdot C_{jj}}\right)$$
   - Sesuai hasil teoretis Levy & Goldberg (NeurIPS 2014), faktorisasi SVD pada matriks PPMI (`TruncatedSVD(n_components=16)`) secara matematis ekuivalen dengan *Word2Vec/Item2Vec Skip-Gram with Negative Sampling*—namun **deterministik, bebas hyperparameter epoch, dan selesai dalam <1 detik**.
   - Vektor 16D dinormalisasi L2, dikelompokkan menjadi 6 klaster dengan `KMeans(n_clusters=6, n_init=20)`, dan diproyeksikan ke 2D dengan `TSNE(perplexity=12, init="pca")`.
   - **Next-Venue Recommender**: Mengambil rata-rata (*centroid*) vektor 16D dari konferensi *seed* seorang peneliti, lalu mengurutkan venue kandidat berdasarkan `cosine_similarity` tertinggi.

### 4.2 Interpretasi Hasil
- **Evaluasi Kritis atas Lift**: Aturan ber-*Lift* tertinggi (`ACM Multimedia, CVPR, NeurIPS -> AAAI, ICCV`, Lift `122,7×`) memiliki `IR = 0,40`. Sebaliknya, `ICLR, ICML -> NeurIPS` memuncaki *Kulczynski* (`0,492`, Conf `80,8%`), namun karena basis penulis `NeurIPS` jauh lebih besar dari irisan `{ICLR, ICML}`, ketimpangannya tinggi (`IR = 0,75`). Pasangan paling seimbang sekaligus kuat adalah `ECOC -> OFC` (`Kulc = 0,482`, `IR = 0,477`, Lift `80,1×`).
- **Mengapa 100% Itemset Bersifat Closed?**: Pada transaksi sebesar 1,82 juta peneliti, hampir mustahil dua himpunan venue berbeda memiliki jumlah peneliti *persis sama* hingga ke satuan; setiap penambahan satu konferensi pasti menurunkan *support*. Sebaliknya, **FPMax** berhasil memangkas **33,1%** (`1.197 → 801` *maximal itemsets*) dengan menghilangkan seluruh subset yang sudah terwakili oleh kombinasi lebih besar.
- **Silo Riset (*Negative Rules*)**: Konferensi regional `ICCCNT` menunjukkan eksklusi mutlak terhadap konferensi flagship internasional (`Lift = 0,09–0,20`; misal `ACM Multimedia vs ICCCNT` hanya 16 penulis bersama dibanding ekspektasi acak 175).
- **Validasi Peta 2D & Recommender**: Tanpa diberi label bidang apa pun, `PPMI–SVD + KMeans` memetakan 6 klaster ekosistem CS dengan presisi tinggi (AI/ML–NLP–HCI, Telecom, Signal/Biomedical/Vision, Robotics/Control, Health/InfoSys, dan silo regional), serta menghasilkan rekomendasi sangat intuitif (misal profil `ICC, GLOBECOM` → `WCNC (1,00)`, `VTC Fall (0,99)`, `VTC Spring (0,98)`).

---

## 5. Modul 5 — Single-Pass Raw XML Macro Analysis (`dblp.xml.gz`)

- **Kode sumber**: [src/xml_macro_analysis.py](file:///Users/macintoshhd/Documents/School/IF4140-Penambangan%20Data/DBLP-Mining_IF4041/src/xml_macro_analysis.py)
- **Output utama**: [13a](file:///Users/macintoshhd/Documents/School/IF4140-Penambangan%20Data/DBLP-Mining_IF4041/outputs/figures/13a_historical_and_arxiv_overlap.png), [13b](file:///Users/macintoshhd/Documents/School/IF4140-Penambangan%20Data/DBLP-Mining_IF4041/outputs/figures/13b_paper_length_and_publishers.png), dan `tables/xml_*.csv`.

### 5.1 Penjelasan Kode & Keputusan Desain

1. **Constant-Memory Streaming Pass (`run_xml_macro_pass`)**
   File `dblp.xml.gz` berukuran 1,04 GiB terkompresi (>4 GiB tak terkompresi). Script memindai seluruh **8.531.697** elemen `<article>` dan `<inproceedings>` dalam **satu kali baca** menggunakan `lxml.etree.iterparse(..., events=("end",), tag=("article", "inproceedings"), load_dtd=True, resolve_entities=True)`.
   Kunci efisiensi RAM berada di akhir tiap iterasi:
   ```python
   elem.clear()
   parent = elem.getparent()
   if parent is not None:
       while elem.getprevious() is not None:
           del parent[0]
   ```
   Baris ini membebaskan memori elemen yang sudah diproses *sekaligus* menghapus referensi *sibling* sebelumnya dari pohon DOM sehingga pemakaian RAM tetap konstan (~250 MB) sepanjang pemindaian.

2. **Empat Ekstraksi Simultan dalam Satu Pass**
   - **Historis 55 Tahun (1970–2025)**: Memisahkan `<article>` dengan `<journal>CoRR</journal>` (arXiv) dari jurnal *peer-reviewed* lainnya dan `<inproceedings>`.
   - **Preprint-to-Conference Matching**: Judul `CoRR` (2014–2025, `789.478` judul unik) dan judul 15 konferensi flagship (2015–2025) dinormalisasi lewat `_norm_title` (lowercase + hapus semua karakter non-alfanumerik, panjang $\ge 15$ karakter) agar kebal terhadap perbedaan tanda baca/kapitalisasi. Pencocokan himpunan berjalan dalam $O(1)$ per paper.
   - **Panjang Makalah (`<pages>`)**: Regex `^(\d+)\s*-\s*(\d+)$` menghitung `end - start + 1` dengan batas kewajaran $\le 100$ halaman (menyaring *article numbers* seperti `102401` yang bukan rentang halaman), lalu mengelompokkannya ke 5 bucket (`1–4`, `5–8`, `9–12`, `13–20`, `>20` pp).
   - **Konsentrasi Penerbit (`<ee>`)**: Mengekstrak prefix DOI (`10.\d{4,6}/`) untuk dipetakan ke penerbit (`10.1109` → IEEE, `10.1007` → Springer, `10.1145` → ACM, `10.18653` → ACL Anthology, dll.) ditambah deteksi URL *open-access* non-DOI (`openreview.net`, `proceedings.mlr.press`, `papers.nips.cc`, `openaccess.thecvf.com`).

### 5.2 Interpretasi Hasil
- **Revolusi Preprint arXiv (1970–2025)**: Publikasi `CoRR/arXiv` meledak **8,2×** dalam satu dekade (`18.430` di 2015 → **`151.712`** di 2025), hampir menyamai volume tahunan seluruh konferensi CS (`199.987`). Di sisi lain, jurnal *peer-reviewed* juga kembali menyalip konferensi sejak 2020 (`242.439` di 2025), didorong oleh jurnal akses terbuka bervolume tinggi (misal *IEEE Access*, *Sensors*).
- **Kesenjangan Budaya Preprint Antar-Bidang**: Antara **63% hingga 70%** makalah di `ICLR` (**70,1%**), `CVPR` (**68,9%**), `NeurIPS` (**67,6%**), `ICML` (**66,3%**), `ICCV` (**66,0%**), `ACL` (**64,5%**), dan `EMNLP` (**63,2%**) memiliki padanan judul di arXiv. Sebaliknya, `CHI` (**14,3%**) dan `ICC` (**13,6%**) masih sangat bergantung pada jalur prosiding formal. (Catatan: angka ini merupakan batas bawah konservatif karena paper yang berganti judul antara versi arXiv dan *camera-ready* tidak terhitung.)
- **Struktur Panjang & Oligopoli Penerbit**: Format **Medium 5–8 halaman** mendominasi (**48,8%**), mencerminkan standar 2-kolom IEEE/ACM dan batas 8 halaman *main body* konferensi ML. Dari sisi infrastruktur penerbitan, tiga raksasa—**IEEE (43,7%)**, **Springer LNCS/CCIS (17,5%)**, dan **ACM (13,8%)**—menguasai **75,0%** seluruh prosiding CS di DBLP, sementara ekosistem *open-access* berbasis komunitas (`ACL Anthology`, `PMLR`, `NeurIPS Proc.`) tumbuh menjadi pilar penting di bidang AI/NLP.

---

## 6. Modul 6 — Studi Kasus Kebijakan Kemdiktisaintek × DBLP/OpenAlex (Track A & Track B)

- **Kode sumber**: [src/kemdiktisaintek/](file:///Users/macintoshhd/Documents/School/IF4140-Penambangan%20Data/DBLP-Mining_IF4041/src/kemdiktisaintek/__init__.py) (`fetch_openalex.py`, `parse_dblp.py`, `build_tables.py`, `track_a.py`, `track_b.py`)
- **Output utama**: [14a](file:///Users/macintoshhd/Documents/School/IF4140-Penambangan%20Data/DBLP-Mining_IF4041/outputs/figures/14a_kemdikti_track_a_niches.png), [14b](file:///Users/macintoshhd/Documents/School/IF4140-Penambangan%20Data/DBLP-Mining_IF4041/outputs/figures/14b_kemdikti_track_b_ml_shap.png), serta `tables/kemdikti_*.csv`.

### 6.1 Penjelasan Kode & Arsitektur 5-Tahap

1. **Stage 1 — Parallel OpenAlex Fetch (`fetch_openalex.py`)**
   Mengambil seluruh karya peneliti berafiliasi Indonesia (`country_code:ID`) dengan topik Computer Science (`topics.field.id:17` — mencakup 3 topik teratas sehingga riset CS terapan di kesehatan/pangan tidak terbuang), memiliki DOI, pada 2018–2026. Untuk menghindari *bottleneck* serial, fetch diparalelkan per tahun (`ThreadPoolExecutor(max_workers=6)`) menggunakan `requests.Session()` keep-alive dengan *backoff* otomatis untuk HTTP 429 dan *stop-rule* biaya (`< $0,90`). Total: **360.138 karya** (~3.601 panggilan, estimasi `~$0,36`).

2. **Stage 2 — Non-Informal DBLP DOI Filter (`parse_dblp.py`)**
   Memindai `data/raw/dblp.xml.gz` secara *streaming* (`gzip.open` + `lxml.etree.iterparse`), hanya menyaring `<article>` dan `<inproceedings>` 2018–2026 dengan atribut `publtype != "informal"` (membuang preprint `CoRR`), dan menormalisasi DOI dari setiap `<ee>` via `DOI_RE`. Menghasilkan **3.176.318 DOI unik**.

3. **Stage 3 — DOI Join, Sector Tagging & Campus Tier Lookup (`build_tables.py`)**
   - Menggabungkan OpenAlex × DBLP berdasarkan DOI ter-normalisasi: menghasilkan **7.216 paper CS Indonesia** (`match rate = 2,00%`, 0 duplikat DOI/`paper_id`) dari **452 institusi pendidikan Indonesia**.
   - **Tagging 5 Sektor Terapan Resmi** (`Kesehatan`, `Pangan`, `Energi`, `Maritim`, `Material_Manufaktur`) berdasarkan `field.id` dan `subfield.display_name` OpenAlex dengan syarat `score >= 0,2` untuk topik sekunder.
   - **Klasifikasi Tier Kampus (status Oktober 2022)**: Pemetaan deterministik untuk 21 `PTN-BH` resmi per Okt 2022, `PTN-nonBH`, dan `PTS` beserta `Java`/`NonJava` diekspor ke `data/kemdiktisaintek/campus_lookup.csv` (`PTN-BH` 50,98%, `PTS` 38,47%, `PTN-nonBH` 10,38%, `Unknown` hanya **0,17%**).
   - **Metrik Sitasi Bebas Kebocoran Waktu (`cite_pct`)**: Menggantikan FWCI yang berubah bulanan, dihitung jumlah sitasi kumulatif hingga tahun batas $T$ lalu diperingkatkan dalam kohort tahun publikasi yang sama:
     $$c_p^{(\le T)} = \sum_{t \le T} \text{cbc}_p(t), \qquad \tilde{r}_p = \text{rank\_pct}_{y(p)}\!\left(c_p^{(\le T)}\right)$$
     Track A memakai `T = 2025` untuk paper 2018–2023; fitur Track B memakai `T = 2022` secara ketat untuk jendela 2018–2022.

4. **Stage 4 — Track A: Association Rule Mining dengan Wilson Lower-Bound Lift (`track_a.py`)**
   Menjalankan `fpgrowth(..., max_len=3)` pada keranjang biner 4.924 paper (2018–2023) berisi Top-6 metode CS, 5 sektor terapan, 3 tier kampus, kolaborasi (`Collab_CrossCampus`, `Collab_Intl`), dan dua luaran (`Out_Industry`, `Out_TopQuartile`). Untuk mencegah rekomendasi palsu akibat sampel kecil atau dominasi 1 laboratorium, diterapkan **Evidence Gate**: $\ge 30$ paper, $\ge 5$ institusi berbeda, pangsa $\le 10\%$, dan **Wilson 95% Lower-Bound Lift $\ge 1,5$**:
   $$\text{Wilson}_{\text{LB}}(k, n) = \frac{\hat{c} + \frac{z^2}{2n} - z\sqrt{\frac{\hat{c}(1-\hat{c})}{n} + \frac{z^2}{4n^2}}}{1 + \frac{z^2}{n}}, \qquad \text{Lift}_{\text{LB}} = \frac{\text{Wilson}_{\text{LB}}(k, n)}{P(B)}$$

5. **Stage 5 — Track B: Predictive ML, GroupKFold & Stop Rule (`track_b.py`)**
   Membangun 11 fitur peneliti (2018–2022, $\ge 3$ paper DBLP) untuk memprediksi ko-afiliasi perusahaan Indonesia di 2023–2025 menggunakan `LightGBM` vs baseline 2-fitur `LogisticRegression` dalam `GroupKFold(5)` berbasis `home_inst`, disertai **Stop Rule**: bila kohort $< 400$ penulis atau positif $< 60$, pelatihan ML dihentikan secara otomatis untuk mencegah *overfitting* ekstrem dan digantikan laporan kesenjangan tier deskriptif.

### 6.2 Interpretasi Hasil & Putusan Evidence Gate

- **Decision A (Track A) — GATE FAIL (0 dari 33 aturan lolos)**:
  - Kandidat sektor terapan terkuat adalah `Sec_Pangan -> Out_TopQuartile` (`n = 81`, 20 institusi, `Conf = 40,7%`, *point lift* `1,62×`). Namun, batas bawah Wilson 95%-nya hanya **`1,22×`** ($< 1,5$), diikuti `Sec_Kesehatan` (`LB = 0,86×`).
  - **Pelajaran metodologis**: Tanpa batas bawah Wilson, `Sec_Pangan` akan keliru direkomendasikan sebagai sub-tema pendanaan khusus padahal ketidakpastian sampelnya masih terlalu lebar.
- **Decision B (Track B) — STOP RULE TERPICU (`514` penulis aktif, hanya `1` positif = `0,19%`)**:
  - Di seluruh 7.216 paper DBLP Indonesia (2018–2026), hanya **3 paper (0,04%)** yang memiliki ko-afiliasi `type="company"` asal Indonesia di OpenAlex (`2` paper di jendela Track A, `1` penulis di kohort Track B).
  - Sesuai protokol `DM.md`, model ML *Hidden Champions* **tidak dijalankan**; temuan ini justru menjadi bukti empiris kuat bagi Ditjen Risbang bahwa **data bibliometrika terbuka tidak memadai untuk memetakan kemitraan industri domestik**—diperlukan integrasi data internal **SINTA/BIMA** (hibah hilirisasi, mitra industri, paten).
- **Temuan Deskriptif Kesenjangan Tier (2018–2023, `4.924` paper)**:
  - Begitu menembus venue DBLP, tingkat *Top-Quartile* nyaris identik lintas tier (`PTN-BH` **26,1%**, `PTN-nonBH` **27,1%**, `PTS` **26,8%**).
  - Menariknya, `PTN-nonBH` mencatat proporsi tertinggi pada **kolaborasi lintas-kampus (50,2%)** dan **kolaborasi internasional (44,6%)** (jauh di atas `PTN-BH` 25,9% & 32,8%), menunjukkan bahwa konsorsium antar-kampus dan jejaring internasional merupakan mekanisme utama peneliti non-PTN-BH menembus publikasi CS bereputasi.

### 6.3 Pivot v3: Keputusan Kebijakan Berbasis Sinyal Kuat untuk Kemendikbudristek

Menindaklanjuti hasil jujur v2 (kegagalan sinyal industri domestik di data terbuka), dikembangkan tiga modul lanjutan (**v3**, **nol biaya API tambahan** pada 7.216 paper lokal) yang menyasar KPI nyata Kemendikbudristek (*IKU 5 & 6, WCU, RIKUB, World Class Professor*):

1. **Track A v3 — High-Impact Grant KPI Blueprint ([track_a_v3.py](file:///Users/macintoshhd/Documents/School/IF4140-Penambangan%20Data/DBLP-Mining_IF4041/src/kemdiktisaintek/track_a_v3.py), Fig [15a](file:///Users/macintoshhd/Documents/School/IF4140-Penambangan%20Data/DBLP-Mining_IF4041/outputs/figures/15a_kemdikti_v3_impact_blueprint.png))**:
   - Menambahkan fitur `Venue_Journal` (`venue_type == "article"`) dan luaran `Out_Top10` ($\tilde{r}_p \ge 0,90$) di samping `Out_Top25` ($\ge 0,75$).
   - **Hasil**: **16 aturan lolos** Wilson 95% LB $\ge 1,5$ lintas 59–242 kampus. Jurnal DBLP mencatat **43,2%** *Top-Quartile* & **18,1%** *Top-10%* dibanding konferensi (`10,5%` & `3,5%` — *multiplier* **4,1×–5,1×**), dengan aturan tertinggi `Tier_PTS + Venue_Journal -> Out_Top10` (**LB = 1,80×**, `n=964`, 118 kampus) dan `Collab_Intl + Venue_Journal -> Out_Top10` (**LB = 1,79×**, `n=1.082`, 87 kampus).
2. **Track B v3 — Hidden Champions Breakthrough ML ([track_b_v3.py](file:///Users/macintoshhd/Documents/School/IF4140-Penambangan%20Data/DBLP-Mining_IF4041/src/kemdiktisaintek/track_b_v3.py), Fig [15b](file:///Users/macintoshhd/Documents/School/IF4140-Penambangan%20Data/DBLP-Mining_IF4041/outputs/figures/15b_kemdikti_v3_hidden_champions.png))**:
   - Memperluas kohort ke `min_pubs >= 2` (**789 peneliti aktif** 2018–22 → 2023–25) dengan 12 fitur bebas kebocoran (`T = 2022`), mengevaluasi dua target terobosan pada subgrup *non-PTN-BH tanpa rekam jejak sebelumnya* menggunakan `GroupKFold(5)` berbasis `home_inst`:
     - **Model B1 (*First International Collaboration*)**: OOF **ROC-AUC = 0,754 / PR-AUC = 0,777** (mengungguli baseline 2-fitur `0,619/0,640`). Pada subgrup target (`n = 176`, **49 positif / 27,8%**), **Lift@Top-10% = 1,69×** (LightGBM) dan **1,90×** (Logistic baseline).
     - **Model B2 (*First Top-Quartile Impact*)**: OOF **ROC-AUC = 0,651 / PR-AUC = 0,653** (`n = 155`, **46 positif / 29,7%**, Lift@Top-10% = **1,35×**).
   - Skor segar **2021–2025** (`T = 2025`) menghasilkan `kemdikti_v3_watchlist_intl_top50.csv` (`493` kandidat) dan `kemdikti_v3_watchlist_topq_top50.csv` (`480` kandidat) untuk *outreach* WCP & mobilitas riset.
3. **Track C — RIKUB Consortium Matchmaker & Bilateral Mobility ROI ([track_c_consortium.py](file:///Users/macintoshhd/Documents/School/IF4140-Penambangan%20Data/DBLP-Mining_IF4041/src/kemdiktisaintek/track_c_consortium.py), Fig [15c](file:///Users/macintoshhd/Documents/School/IF4140-Penambangan%20Data/DBLP-Mining_IF4041/outputs/figures/15c_kemdikti_v3_rikub_and_bilateral.png))**:
   - **RIKUB Matchmaker**: Membangun vektor TF-IDF `(method, applied_sector, venue_key)` untuk seluruh kampus dengan $\ge 20$ paper, menyaring pasangan *PTN-BH × Non-PTN-BH/PTS* yang memiliki **0 co-authored paper** sebelumnya, lalu meranking **Top-25 pasangan konsorsium** (`UNP × UNJ` InfoSys `cos=0,84`, `UGM × UNSRI` Networks `0,69`, `USK × Telkom U/PENS` CV & PR `0,60–0,66`, `UNPAD × UNUD` `0,61`).
   - **Bilateral Partner ROI**: Mengekstrak kode negara mitra asing dari `openalex_raw.jsonl` untuk paper 2018–2023. Temuan mengejutkan: **Jepang** (`301` paper, mitra #3 terbesar) memiliki tingkat *Top-Quartile* di bawah baseline (**20,3%** vs `25,2%`), sedangkan **AS (`46,7%`), Tiongkok (`46,0%`), Arab Saudi (`49,0%`), Australia (`40,6%`), dan Korea Selatan (`40,5%`)** menghasilkan ROI dampak >2× lebih tinggi.

---

## 7. Keterbatasan Metodologis & Ringkasan Verifikasi

1. **Title-Only NLP**: Analisis *Topic Burst* dan *Semantic Drift* menggunakan kolom `title` (tanpa abstrak/full-text). Ini memberikan presisi tinggi (kata di judul mencerminkan fokus utama paper), namun dapat *underestimate* metode yang sudah menjadi standar implisit.
2. **Konvensi Urutan Penulis**: Interpretasi *First-Author = Student/Lead* dan *Last-Author = Senior/PI* berlaku sangat kuat di AI/ML, Vision, Systems, dan HCI, tetapi tidak berlaku pada sub-bidang *Theoretical CS* (`STOC/FOCS/SODA`) yang menggunakan urutan alfabetis.
3. **Jeda Indeksasi 2025**: Sama seperti temuan pada Task 1–2, beberapa prosiding IEEE akhir 2025 (`EMBC`, `IGARSS`) belum masuk pada snapshot 19 November 2026; seluruh grafik telah menandai sel tersebut secara eksplisit (`—`) agar tidak dibaca sebagai penurunan nol.
4. **Verifikasi Otomatis**:
   - Seluruh 5 modul berhasil dieksekusi (`exit code 0`) menghasilkan 20 tabel CSV dan 10 grafik publikasi (`09a`–`13b`, `.png` & `.pdf`).
   - `PYTHONPATH=. .venv/bin/python tests/test_pipeline.py` → `All pipeline unit tests PASSED!`.
   - `typst compile --root . reports/presentasi.typ reports/presentasi.pdf` → sukses, tepat **62 halaman** tanpa *slide overflow*.
