# Campagna COORDINATE su Leonardo

La campagna include RQ1, RQ2 con i pesi di completamento 0, 0,5 e 1, RQ3,
RQ4 e la prova di robustezza delle fault windows. La griglia attuale contiene
6.910 simulazioni e usa dieci ripetizioni per ogni condizione. I confronti
tra meccanismi o obiettivi nella stessa condizione sono appaiati per seed.
RQ3 usa lo stesso seed per CE, SD, FD e DA entro ciascuna condizione, con
esecuzioni indipendenti da RQ1.

## Lancio automatico dal Mac (consigliato)

Tutto si fa con i file `.command` nella cartella principale del repository,
con un doppio clic in Finder (stesso schema di AgenticTimeRobustness).

| File | Cosa fa |
|---|---|
| `LEONARDO_1_TEST.command` | Prova veloce: copia il codice, prepara l'ambiente, sottomette due ripetizioni da un giorno e a fine prova riporta risultati e grafici. |
| `LEONARDO_2_CAMPAGNA_COMPLETA.command` | Campagna completa (chiede conferma). Al termine risultati e grafici arrivano da soli sul Mac, con una notifica. |
| `LEONARDO_STATO.command` | Stato di job, task completati ed eventuali errori. Rinnova il certificato CINECA se è scaduto. |
| `LEONARDO_RIPRENDI.command` | Riprende l'ultima campagna dopo job falliti o scaduti, riusando i task già completati. |
| `LEONARDO_RIPORTA_RISULTATI.command` | Riporta a mano risultati e log e rigenera i grafici (di norma lo fa già l'attesa automatica). |
| `LEONARDO_RIAVVIA_ATTESA.command` | Riavvia l'attesa automatica sul Mac, ad esempio dopo un riavvio. |
| `GENERA_GRAFICI.command` | Rigenera figure e tabelle di RQ1–RQ4 dall'ultima campagna riportata. |
| `RQ4_SCALABILITA_MAC.command` | Esegue sul Mac lo sweep RQ4 (profilo hardware "Commodity") da confrontare con Leonardo. |

Utente, account Slurm e indirizzo per `step ssh login` sono in
`ssh_helper.sh` (`LEONARDO_USER`, `SBATCH_ACCOUNT`, `STEP_ACCOUNT`) e si
possono cambiare esportando la variabile prima del lancio.

Il codice viene copiato in `~/COORDINATE-2.0` su Leonardo e ogni lancio
crea una nuova campagna in `$SCRATCH/coordinate-<modo>-<data>`; il puntatore
all'ultima è in `~/COORDINATE-2.0/campaigns/latest-<modo>`. La revisione git
del Mac, con l'impronta delle modifiche non committate, finisce in
`merged/git_revision.txt`.

I risultati arrivano in `results/leonardo-<modo>-<data>/`:
`merged/` (dati e statistiche), `logs/` (log Slurm), `figures/` (figure e
tabelle LaTeX del paper, con un `README.md` che elenca cosa è stato
generato). Una copia di `merged/` resta su Leonardo in
`$WORK/coordinate-results/`, perché lo scratch viene ripulito.

Figure e tabelle prodotte da `Paper Results/make_paper_figures.py`:

| RQ | Figure | Tabelle |
|---|---|---|
| RQ1 efficacia | `rq1_completion_rate.pdf`, `rq1_relative_latency.pdf` | `tables/rq1_headline.tex`, `tables/rq1_stats_report.md` |
| RQ2 switch | `rq2_objective_weights/rq2_timeline_90d.pdf`, `rq2_mechanism_time_by_phase.pdf` | `tables/rq2_switches.tex` (`tab:rq2_switches`) |
| RQ3 overhead | `rq3_wall_time.pdf` | `tables/rq3_overhead.tex` |
| RQ4 scalabilità | `rq4_scalability.pdf` | `rq4_profiles.csv` |

RQ4 esegue su Leonardo lo sweep di carico, flotta e numero di stanze
(`run_rq4_experiments.py --extended-sweep`, 440 simulazioni CE/DA). La figura
mette a confronto i profili hardware presenti nei dati: Leonardo e il Mac
(`Paper Results/RQ4/runs.csv`, prodotto da `RQ4_SCALABILITA_MAC.command`)
quando provengono dallo stesso profilo sperimentale.

## Lancio manuale dal nodo di login

Usa sul cluster una copia del repository che includa le modifiche locali
del simulatore e gli script di questa cartella. I cinque profili delle fault
windows sono definiti negli script e il lancio non richiede le cartelle dei
risultati locali.

```bash
export SBATCH_ACCOUNT=ACCOUNT_CINECA
bash scripts/leonardo/submit_10x.sh test
```

Sostituisci `ACCOUNT_CINECA` con il codice del progetto assegnato al tuo
utente. Il test esegue due ripetizioni da un giorno su un sottoinsieme delle
condizioni e verifica l'unione dei risultati. Quando il job di merge del
test risulta completato, lancia la campagna.

```bash
bash scripts/leonardo/submit_10x.sh full
```

Il primo lancio prepara Python e RTLola sul nodo di login. Se il modulo
Python disponibile ha un altro nome, impostalo con
`LEONARDO_PYTHON_MODULE`. Se hai già un eseguibile Linux x86-64 compatibile,
indicalo con `LEONARDO_RTLOLA_BINARY`. Altrimenti viene usato l'installer
RTLola del repository.

## Risorse e comparabilità

Ogni job di simulazione usa un nodo DCGP esclusivo su `dcgp_usr_prod`.
Ogni simulazione gira da sola, con affinità a due core fisici dello stesso
socket, librerie numeriche a un thread e file temporanei su disco locale
del nodo. Il simulatore e RTLola, attivo in DA, condividono la stessa
assegnazione dei core. Tutte le prove usano la stessa copia del sorgente,
lo stesso ambiente Python e lo stesso binario RTLola. I job controllano
l'hardware DCGP e l'affinità effettiva. Il merge verifica le firme dei nodi
e dell'ambiente, incluse le versioni di kernel e Python.

Il parallelismo è distribuito su tre array che, nel lancio completo,
possono occupare fino a 500 nodi esclusivi contemporaneamente se il progetto
e la coda lo consentono.

| Array | Nodi contemporanei al massimo | Tempo per job |
|---|---:|---:|
| RQ1 | `RQ1_MAX_NODES=300` | `RQ1_TIME=04:00:00` |
| RQ3 / RQ4 | `RQ3_MAX_NODES=120` | `RQ3_TIME=08:00:00` |
| RQ2 / fault windows | `AUX_MAX_NODES=80` | `AUX_TIME=04:00:00` |

Per contenere l'occupazione del progetto, abbassa i tre limiti di
concorrenza. Ogni prenotazione resta a nodo esclusivo. Leonardo DCGP ha
112 core fisici per nodo e il costo dell'isolamento va considerato nel
budget del progetto.

## Risultati e ripresa

La campagna vive in `$SCRATCH/coordinate-leonardo-full` o
`$SCRATCH/coordinate-leonardo-test`. Puoi impostare `CAMPAIGN_ROOT` a un
percorso assoluto diverso. I log Slurm sono in `logs/`, i risultati del
merge in `merged/`. Copia `merged/` nello spazio persistente del progetto
prima della scadenza dei file su scratch.

Il merge esegue il test bilaterale di Mann–Whitney U e calcola
l'A₁₂ di Vargha–Delaney per ogni confronto. I risultati sono in
`merged/stats/<suite>/rank_tests.csv`. Per i seed appaiati riporta
anche il test esatto dei ranghi con segno. Le colonne con suffisso
`_holm` applicano la correzione di Holm tra le configurazioni dello stesso
confronto e della stessa metrica.
Per le fault windows, `merged/stats/FAULTS/by_phase/rank_tests.csv` riporta
gli stessi confronti per fase, classificando i colli in base all'istante
di creazione.

Il merge parte dopo il successo dei tre array. Verifica la copertura delle
ripetizioni e raccoglie i risultati, le serie temporali disponibili e il
manifest della campagna. Per la robustezza confronta inoltre l'impronta dei
colli in arrivo tra tutti i meccanismi e profili dello stesso seed.

Per riprendere un'esecuzione interrotta, rilancia lo stesso comando quando
i job precedenti sono terminati. I casi già completati vengono riutilizzati.
Per cambiare codice, dipendenze o suddivisione della griglia, usa una nuova
`CAMPAIGN_ROOT`.
