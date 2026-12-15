<p align="center"><img src="assets/banner.png" alt="SwipeReel" width="100%"></p>

**SwipeReel** genera di continuo video verticali da 10 secondi, divertenti, con la **tua faccia**. Un agente AI inventa le gag, LTX le trasforma in video, e tu li giudichi dal telefono con uno **swipe** come su Tinder. Ogni volta che giudichi puoi dire **perché** (toccando un motivo, scrivendo o con un vocale): l'agente impara e migliora.

Tutto gira in locale sul tuo PC. Nessun servizio a pagamento, nessun dato esce da casa tua.

## Come funziona

```
  Qwen (Ollama) ──idea──▶ LTX 2.5 (ComfyUI) ──video──▶ coda ──▶ 📱 swipe
       ▲                                                          │
       └────────── gusti + motivi (testo / vocale) ◀──────────────┘
```

- **Ciclo infinito** con un interruttore (dal PC o dal telefono). Spento = si ferma subito e libera la GPU.
- **Swipe**: destra 👍 = salvato nei preferiti, sinistra 👎 = cancellato. Dopo ogni swipe compare il pannello del motivo (facoltativo).
- **Scroll infinito**: scorri verso l'alto per passare oltre senza giudicare; i video non giudicati ritornano in un giro continuo, come su TikTok.
- **🧠 Thinking**: cosa pensa e cosa fa l'agente in diretta (fase attuale, idea con il suo «perché» in prima persona, scene scritte per LTX, profilo dei tuoi gusti, errori). Tocca una scheda per leggerla tutta.
- **❤️ Galleria dei preferiti**: i video salvati in una griglia con le miniature; tocca per guardarli, salvarli nella galleria del telefono o farli modificare dall'AI.
- **Bozze e HD**: ogni video nasce come bozza (veloce). Solo se lo metti 👍 viene rifatto in alta qualità (1080p, Real-ESRGAN) in background.
- **Durata variabile**: di base 10 secondi (2 clip da 5 s). Se l'idea è complicata, o la proposta chiede un video più lungo, l'agente sceglie 15 o 20 secondi (3 o 4 clip in catena). Più lungo significa più tempo di generazione e di HD.
- **Regole dell'agente**: sei un ragazzo (niente look o trend femminili come base delle idee, salvo richiesta esplicita tua); vestiti sempre coperti e non rivelanti; esplosioni cinematografiche; audio semplice con un ritmo chiaro; proposte vaghe = una sola gag concreta e veloce sul tema esatto; il video parte con un busto nel colore del vestito e il primo quarto di secondo viene tagliato. Niente video su persone reali legate a reati gravi (la proposta viene segnata come non eseguita).
- **Foto assurde**: ogni tanto, al posto del video, una foto folle (una mucca in ufficio, un rinoceronte volante) generata con Z-Image. Si giudicano nello stesso swipe; la quota si regola con `photo_share`. Se una proposta parla di «foto» o «immagini» (e non di «video»), o se l'idea lo richiede, la foto è **con la tua faccia** incollata su uno sfondo assurdo (es. un razzo sulla luna).
- **Schede trend, balli e musica**: l'agente le elenca e ti chiede «ti piace?» nello stesso swipe, con un'anteprima del ritmo (sintetizzata: stile e tempo, non la canzone originale). Le risposte guidano le idee. Se non rispondi, le schede scadono dopo 2 ore e l'agente va avanti da solo.
- **🔔 Squillo**: un servizio in background ti fa suonare il telefono (suoneria ripetuta fino a 1 minuto) quando c'è una domanda nuova, anche con l'app chiusa; per i video nuovi c'è una notifica normale. Serve essere sulla stessa rete del PC.
- **🗑 Elimina dai preferiti**: scegli le miniature da eliminare, oppure «Vecchi…» (oltre 7 o 30 giorni, tutti tranne gli ultimi 10). L'agente ricorda comunque che ti erano piaciuti.
- **🚩 Report**: tocca la bandierina in alto, scrivi o racconta cosa non va. Il video che stai guardando viene tolto dal feed e cancellato, e la segnalazione compare nel pannello PC ("Segnalazioni dal telefono"). Se stai guardando un video scegli se la segnalazione riguarda **quel video** (viene tolto) oppure **altro** (l'app in generale: il video resta).
- **Ambienti e vestiti sempre diversi**: la tua testa viene ritagliata dal muro della foto e messa sopra l'ambiente della gag (generato con Z-Image); i vestiti li sceglie la gag, non la foto. Serve una foto con sfondo uniforme; se il ritaglio non è affidabile si usa la foto originale.
- **Il tuo volto**: la foto viene descritta da un modello di visione (capelli, vestiti, sfondo) e l'agente scrive scene in primo piano, con il viso sempre visibile.
- **Proposte** 💡: scrivi o racconta un video che vuoi. Passa davanti alle idee dell'agente.
- **Montaggio**: allega un video (o scegline uno tra i preferiti) e scrivi cosa cambiare. Taglio, velocità, titolo, dissolvenze e voce narrante con ffmpeg; cambio di stile o contenuto con LTX video-to-video.
- **Trend**: scrivi nel pannello i balletti e i suoni del momento, incolla link TikTok nelle proposte (si leggono solo i metadati pubblici) o collega una tua istanza SearXNG per la ricerca automatica.
- **Pannello PC** su `http://localhost:8787`: foto del viso, interruttore, stato, impostazioni, QR per collegare il telefono, cosa ha imparato l'agente.

## Requisiti

| Cosa | Note |
|---|---|
| PC Linux con GPU NVIDIA | testato su RTX 5070 12 GB |
| [Ollama](https://ollama.com) + un modello Qwen grande | di default `coffeemeist3r/qwen4-35b-iq2xxs`, cambiabile dal pannello |
| ComfyUI + LTX 2.5 con gli script `long_video.py` / `ltx_gen.py` | **non inclusi in questo repository**: percorso con `LTX_TOOLS` (default `~/ltx-tools`) e Python di ComfyUI con `COMFY_PY` (default `~/comfyui-venv/bin/python`) |
| ffmpeg, Python 3.10+ | `yt-dlp` facoltativo (link TikTok nelle proposte) |
| Android 11+ | per l'app; per compilarla servono Android SDK e JDK 17/21 |

## Installazione

```bash
git clone <questo repository> swipereel && cd swipereel
./install.sh --service --apk
```

- `./install.sh` controlla i requisiti, crea l'ambiente Python e le cartelle.
- `--service` installa il servizio utente: il server parte da solo a ogni login e gira in background.
- `--apk` compila l'app Android in `SwipeReel.apk`.
- Senza `--service` avvia a mano con `./run.sh`.

Se i percorsi di LTX/ComfyUI sono diversi dai predefiniti, scrivili in `~/.config/swipereel.env` (letto dal servizio):

```
LTX_TOOLS=/percorso/ltx-tools
COMFY_PY=/percorso/comfyui-venv/bin/python
```

## Collegare il telefono

1. Installa `SwipeReel.apk` sul telefono: scaricalo dalla pagina **Releases** del repository (serve accedere a GitHub, il repo è privato) oppure compilalo con `./install.sh --apk`. Da PC: `adb install -r SwipeReel.apk`.
2. Apri `http://localhost:8787` sul PC: lì vedi indirizzo, codice e QR.
3. Nell'app inserisci indirizzo e codice (oppure scansiona il QR con la fotocamera: si apre l'app già collegata).
4. Carica almeno una tua foto frontale nel pannello e accendi l'**Agente**.

PC e telefono devono stare sulla stessa rete (Wi-Fi o VPN come Tailscale). Da fuori rete il server richiede sempre il codice di abbinamento.

## Cose da sapere

- **GPU condivisa**: Qwen e LTX non entrano insieme in 12 GB. Il ciclo li alterna: mentre genera, la GPU non è libera per altro. Spegni l'interruttore per riaverla.
- **Tempi**: ogni video richiede alcuni minuti. La coda si ferma a 30 video non giudicati (impostabile) o se lo spazio libero scende sotto 8 GB.
- **Musica**: LTX crea una musica propria nello stile descritto; non può usare una canzone reale.
- **Faccia**: il video parte da una tua foto come primo fotogramma; la somiglianza può calare nel corso della clip.
- **Trend TikTok**: TikTok non offre un'API pubblica per i trend, e questo progetto non fa scraping delle sue API interne. Le fonti sono quelle elencate sopra.
- **Interruttore agente**: verde = acceso, rosso = spento (app e pannello PC).
- **Scarica**: il tasto ⬇ (e «Guarda e salva» nei preferiti) chiede al PC di creare prima la versione HD, con priorità, e poi la scarica e la salva in galleria. Serve l'agente acceso; se l'HD non riesce si può salvare la bozza.
- **Squillo**: le domande dell'agente fanno squillare il telefono solo dalle 8 alle 21 e se il Non disturbare è spento. Altrimenti arrivano come notifiche normali.
- **Swipe**: il gesto si blocca su un asse. Lo scroll verso l'alto è facile e veloce; per votare serve un gesto orizzontale deciso.
- **Posa ed espressione**: l'agente varia posizione, sguardo ed espressione dei video e non usa sempre il sorriso verso la camera; le richieste di ballo possono avere inquadratura più larga.
- **Modalità veloce**: si attiva dalle impostazioni (⚙️); con la modalità attiva like e dislike non chiedono il motivo.
- **Download in background**: Scarica (dalla card o dai preferiti, anche con più video scelti) mette tutto in coda; intanto puoi scorrere. Un badge ⬇ in alto sulla card mostra l'avanzamento e permette di annullare.
- **Fuori casa**: installa Tailscale sul PC e sul telefono (stesso account). L'app impara da sola l'indirizzo Tailscale del PC e, se l'indirizzo di casa non risponde, passa a quello da sola.
- **Durate esatte**: nelle proposte scrivi «7 secondi», «25 sec»... e il video dura quanto chiesto (3-60 s). Coda massima predefinita: 1000 video.
- **Motore video**: MiniMax H3 (locale, in ComfyUI) al posto di LTX uncensored: fino a 15 s in un colpo solo (stessa faccia per tutto il video), audio nativo, prompt scritti secondo per secondo. Si cambia con `engine` (`h3` / `ltx`) nella configurazione.
- **Privacy**: foto, video, voti e vocali stanno in `data/` (ignorata da git). Il codice di abbinamento è in `data/studio.db`.

## Struttura

```
server/        API + pannello web (FastAPI): main.py, worker.py, agent.py, trends.py, stt.py, store.py
android/       app Android (Java, nessuna dipendenza esterna)
assets/        logo e banner
install.sh     installatore      run.sh / install-service.sh   avvio e servizio
```

## Comandi utili

```bash
./run.sh                                    # avvio manuale
journalctl --user -u ai-tiktok-studio -f    # log del servizio
systemctl --user disable --now ai-tiktok-studio   # ferma e disattiva il servizio
```
