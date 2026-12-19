<p align="center"><img src="docs/banner.png" alt="Pylo — turni della Medicina D" width="100%"></p>

# Pylo — turni della Medicina D (10° piano Ala Lunga)

<p align="center">
  <a href="https://github.com/bbaldini/pylo/releases/latest/download/Pylo.exe"><b>⬇️ Windows</b></a> &nbsp;·&nbsp;
  <a href="https://github.com/bbaldini/pylo/releases/latest/download/Pylo-mac-apple-silicon.zip"><b>⬇️ Mac (Apple M1–M4)</b></a> &nbsp;·&nbsp;
  <a href="https://github.com/bbaldini/pylo/releases/latest/download/Pylo-mac-intel.zip"><b>⬇️ Mac (Intel)</b></a> &nbsp;·&nbsp;
  <a href="https://github.com/bbaldini/pylo/releases/latest/download/Pylo-linux-x86_64.tar.gz"><b>⬇️ Linux</b></a>
</p>

**Pylo** è l'app per preparare i turni del reparto (Ospedale Maggiore, AUSL di Bologna): turni giorno per giorno come nel foglio
del reparto, griglia del gruppo guardie, desiderata e assenze, statistiche per medico e Pylo, l'assistente (il batterio
verde) a cui chiedere cambi di turno, anche allegando file.

## Scaricare l'app

Le versioni pronte sono nella pagina **Releases** del repository (su GitHub, colonna a destra → *Releases* → l'ultima).
Il repository è privato: per scaricare bisogna essere entrati in GitHub con un account che ha accesso.

### Windows
1. Scarica `Pylo.exe`.
2. Doppio clic. Se compare «Windows ha protetto il PC»: *Ulteriori informazioni* → *Esegui comunque* (l'app non è firmata).
3. Conviene spostarla sul Desktop.

### Mac (iMac)
1. Controlla che Mac hai: menu  → *Informazioni su questo Mac*.
   - «Chip Apple M1/M2/M3/M4» → scarica `Pylo-mac-apple-silicon.zip`
   - «Processore Intel» → scarica `Pylo-mac-intel.zip`
2. Apri lo zip (doppio clic): compare **Pylo**. Trascinalo nella cartella **Applicazioni**.
3. La prima volta: tasto destro (o ctrl+clic) sull'app → **Apri** → **Apri**. L'app non è firmata da Apple, quindi la prima
   volta il doppio clic viene bloccato; dopo si apre normalmente.
   Se il Mac dice che l'app «è danneggiata»: apri *Terminale* e scrivi
   `xattr -dr com.apple.quarantine "/Applications/Pylo.app"`, poi riprova.
4. Serve macOS 12 o più recente.

### Linux
1. Scarica `Pylo-linux-x86_64.tar.gz` ed estrailo (doppio clic, oppure `tar xzf Pylo-linux-x86_64.tar.gz`).
2. Nella cartella `Pylo-linux` lancia `./installa.sh`: Pylo compare nel menu delle applicazioni (e nel terminale come `pylo`).
   In alternativa si avvia direttamente con `./Pylo`.
3. Su Linux Pylo si apre nel browser predefinito. Per uscire: pulsante **⏻ Chiudi Pylo** in basso a sinistra
   (oppure chiudi la pagina: si spegne da solo dopo un minuto e mezzo).
4. Funziona sulle distribuzioni recenti a 64 bit (Ubuntu 22.04 o più nuove, Fedora, Debian 12…).

## Pylo, l'assistente: OpenAI o Claude

In ⚙️ *Impostazioni → Assistente* si inserisce la chiave e si sceglie il motore (in automatico: OpenAI se c'è la sua chiave, altrimenti Claude).

- **OpenAI** (ChatGPT): chiave API da platform.openai.com → API keys, con credito prepagato (Billing). Modello predefinito `gpt-5.6-terra`, modificabile.
- **Claude** (Anthropic): chiave API da platform.claude.com → API Keys.

Entrambi lavorano via Internet, leggono anche foto e PDF e ogni messaggio ha un piccolo costo. Se il credito finisce, Pylo lo dice.

## Mese nuovo e medici nuovi (tutto dall'app)

1. **Medici nuovi**: *Medici → ＋ Aggiungi medico* (nome, cognome, iniziali), poi nel suo profilo le regole: notti, festivi,
   esenzioni, giorni esclusi. Si può anche scrivere a Pylo: «aggiungi il dottor Marco Rossi, non fa le notti».
2. **Turni del mese dal foglio del reparto** (per esempio gennaio): *Storico → trascina l'Excel*. Se nel file ci sono nomi che
   non sono medici del reparto, l'app chiede se sono medici nuovi: un clic e vengono aggiunti, con i loro turni.
   Dopo aver aggiunto i medici nuovi conviene ricaricare lo stesso file, così l'app legge anche notti e assenze.
3. **Generare i turni** da gennaio 2027 in poi: *Turni → ✨ Genera turni di gennaio*, dopo aver inserito la griglia guardie del mese.

## Dove sono i dati

Tutto resta sul computer:
- Windows: `%APPDATA%\Pylo\turni.json`
- Mac: `~/Library/Application Support/Pylo/turni.json`
- Linux: `~/.config/Pylo/turni.json`

Per portare i turni da un computer all'altro (per esempio dal PC all'iMac): *Impostazioni → Salva un backup* sul primo,
*Ripristina un backup* sul secondo. Gli Excel esportati vanno in `Documenti/Turni Medicina D` (stesso formato del foglio
del reparto: un foglio per mese più il RULLO).

### Archivio condiviso (stessi dati su tutti i computer)

Con Pylo Hub su un server (*Impostazioni → Pylo Mobile → Server*), *Impostazioni → ☁️ Archivio condiviso → Collega questo
computer* mette l'archivio sul server: ogni computer collegato vede e modifica gli stessi medici, turni, storico, griglie,
assenze e desiderata.
- Il primo computer carica i suoi dati; gli altri scelgono «Usa i dati del server» (la loro copia vecchia resta nella cartella dei dati).
- Le modifiche fatte su due computer si uniscono da sole (giorno per giorno, medico per medico); se due computer cambiano
  la stessa cosa vince il primo che ha salvato, e l'altro trova la sua versione in una copia `turni.json.prima-di-unire-*`.
- Senza rete Pylo funziona sulla copia locale e manda le modifiche appena può.
- Restano su ogni computer: conversazione con Pylo, allegati, «Annulla», chiavi API.
- Sul server l'archivio è un solo JSON compresso (`archivio.json.gz`, pochi KB l'anno), con copie in `archivio-copie/`:
  ogni ora per 2 giorni, ogni giorno per 90 giorni, poi una al mese. Gli Excel importati non vengono conservati
  (si tengono solo i turni letti); gli allegati della chat perdono il file originale dopo 30 giorni (resta il testo).

## Pylo Mobile (web app per i telefoni) — prova in rete locale

Ogni medico ha sul telefono i propri turni (anche in PDF e nel calendario del telefono), il calendario del team, gli annunci
e le richieste: ferie, malattia, desiderata, corsi/congressi. Il responsabile approva o rifiuta dal telefono.

1. In Pylo: *Impostazioni → Pylo Mobile → Attiva*. Pylo avvia un piccolo server (Pylo Hub) sulla porta 8810.
   La prima volta Windows chiede il permesso di rete: «Consenti» per le reti private.
2. Scegli il responsabile, poi per ogni medico *Collega un telefono*: compare un QR con un codice (vale 7 giorni, una volta sola).
3. Il medico inquadra il QR con la fotocamera (telefono sulla **stessa rete Wi-Fi** del computer). Su iPhone, in Safari:
   *Condividi → Aggiungi alla schermata Home* e Pylo diventa un'icona come un'app.
4. In *Turni*, *📱 Pubblica sui telefoni* manda il mese a tutti con un annuncio; i cambi successivi arrivano da soli.

Come funzionano le richieste:
- **Malattia**: registrata subito, non si rifiuta. I turni non si spostano da soli: il responsabile chiede dal telefono chi può
  coprire e i colleghi rispondono sì/no.
- **Ferie, desiderata, corsi/congressi**: il responsabile approva o rifiuta (dal telefono o dal computer).
- In tutti i casi la griglia cambia solo dal pulsante arancione **👁 Prospetto suggerito** in *Turni*: Pylo propone i cambi con
  le regole di sempre (per la malattia solo tra chi ha detto sì); con *Applica alla griglia* diventano definitivi e arrivano ai telefoni.

Così (hub sul computer) funziona solo con il computer acceso, Pylo aperto e i telefoni sulla stessa rete.

### Pylo Hub su un server (anche fuori casa, con la rete del telefono)

Pylo Hub (`app/hub/hub.py`, solo libreria standard di Python, anche 3.8) può girare su un NAS o un server raggiungibile in HTTPS:
`python3 -m hub.hub --host 127.0.0.1 --port 8810 --admin-key CHIAVE --trust-proxy` (dalla cartella `app`; i dati vanno in
`PYLO_HUB_DATA`). Con Docker: `PYLO_HUB_KEY=CHIAVE docker compose -f nas/docker-compose.yml up -d --build`.
Per renderlo raggiungibile senza aprire porte sul router: Tailscale Funnel (`tailscale funnel --bg 8810`) o Cloudflare Tunnel.

In Pylo: *Impostazioni → Pylo Mobile → Server per usarlo fuori casa* → indirizzo (https://…) e la stessa chiave.
I telefoni si sincronizzano con qualsiasi rete, anche a computer spento; le modifiche fatte in Pylo arrivano ai telefoni
quando Pylo è aperto. Cambiando server, i telefoni vanno ricollegati con un nuovo codice.

## Pylo sull'iPad (Pylo completo dal server)

Sul server, accanto a Pylo Hub, gira lo stesso Pylo del computer (`app/web.py`): si apre dal browser all'indirizzo
del Hub seguito da `/pylo/` (per esempio `https://pylo-hub.esempio.ts.net/pylo/`). Serve per fare i turni dall'iPad.

- **Entrare**: una password sola (quella del responsabile), con «Ricordami» per 30 giorni. Dopo 5 tentativi sbagliati
  bisogna aspettare (1, 2, 4… minuti, al massimo un'ora).
- **Aggiungerlo alla Home dell'iPad**: in Safari *Condividi → Aggiungi alla schermata Home*; si apre come un'app.
- **Stessi dati del computer**: lavora sull'archivio condiviso, quindi le modifiche fatte sull'iPad arrivano su Pylo nel
  computer (e viceversa) in pochi secondi. Serve che l'archivio condiviso sia già stato caricato da un computer.
- **Cosa non c'è dall'iPad**: la chat con Pylo, le impostazioni dei telefoni (Pylo Mobile), le chiavi API, la cartella dei dati.
  Excel e backup si scaricano (sull'iPad: *Salva su File* o *Apri in Excel*).

Sul server (Python 3.8 o più recente; `openpyxl`, `xlrd` e `pypdf` anche solo copiati in una cartella `lib`):
```
cd app && PYTHONPATH=../lib python3 web.py --data ../web-dati --set-password            # sceglie o cambia la password
cd app && PYTHONPATH=../lib python3 web.py --data ../web-dati --hub http://127.0.0.1:8810 \
         --key-file ../chiave --port 8811                                              # avvio
tailscale funnel --bg --set-path=/pylo http://127.0.0.1:8811                           # /pylo → Pylo, / → Pylo Hub
```
Cambiare la password chiude tutte le sessioni aperte. Gli accessi (riusciti e sbagliati) finiscono nel log del server.

## Regole

- Feriali (lun-ven): RESPO (solo LB, quando avanza), Settore 1, Settore 2 (8-14), Pomeriggio (14-20).
- Prefestivi (sabato o vigilia): Settore 1, Settore 2, Pomeriggio prefestivo (una persona).
- Festivi: Festivo giorno 8-20, oppure diviso 8-14 / 14-20 (per chi non fa 12 h, es. Ansaloni; nel foglio «ANSALONI/PARENTI»).
- Notti 20-8: solo quelle che la griglia del gruppo guardie assegna al reparto (Punto 1, Punto 3).
- Pomeriggi feriali e prefestivi coperti da Medicina A (MeA): si segnano in griglia e vanno controllati prima di generare.
- Riposi (modificabili): notte feriale → a casa il giorno dopo; notte prefestiva → i due giorni dopo;
  notte festiva → il giorno prima e il giorno dopo; notte extra in altro ospedale → il giorno dopo.
- Turni extra orario in altri ospedali (Vitale: Vergato, Loiano, Porretta): non contano nelle ore del reparto.
- Minimo 38 h/settimana di media: la colonna «In più» mostra chi avanza, per assegnargli un'attività della mattina (8-14).
- Attività (consulenze, ambulatorio, day service…): elenco modificabile in Impostazioni → Attività.
- Continuità delle mattine: blocchi di ~3 mattine sullo stesso settore. Rotazione come nel foglio RULLO.
- Profili: esenzioni, settimana tipo (Cenni: ambulatorio il martedì, niente notte lun/mar), niente 12 h, limiti, note.
- I turni presi dal foglio sono eccezioni concordate; la generazione automatica parte da gennaio 2027.

## Per chi sviluppa

```
cd app && TURNI_DATA=/tmp/turni PORT=8817 python3 server.py      # interfaccia su http://127.0.0.1:8817
powershell -ExecutionPolicy Bypass -File build_windows.ps1       # exe per Windows, in locale
git tag v1.0.1 && git push origin v1.0.1                         # GitHub compila Windows + Mac e pubblica la Release
```

File in `app/`: `core.py` (calendario, regole, generatore, controlli, statistiche), `service.py` (operazioni sui dati),
`chat.py` (Pylo: OpenAI oppure Claude, con gli stessi strumenti), `excel_io.py` (lettura del foglio del reparto ed export),
`server.py` (server locale su 127.0.0.1), `main.py` (finestra nativa con pywebview), `static/` (interfaccia).
