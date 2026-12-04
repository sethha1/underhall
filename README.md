# Underhåll

**Ladda ner:** [Windows-installation och Android-app (Releases)](https://github.com/sethha1/underhall/releases)

Ett lokalt underhållssystem för villan och dina tillgångar, upplagt ungefär som MaintMaster och kopplat till Home Assistant.

## Vad det gör

| Del | Motsvarar i MaintMaster | Innehåll |
|---|---|---|
| **Objekt** | Objektträd | Hierarki (Villan → Vatten och avlopp → Varmvattenberedare …) med fabrikat, modell, serienummer, garanti, inköpspris, livslängd, bilder och dokument (manualer, kvitton), reservdelar och historik. Bilder från objektets arbetsordrar samlas också på objektet. |
| **Underhållsplaner** | Förebyggande underhåll (FU) | Kalenderstyrda (var 6:e månad, varje år …) eller **mätarstyrda** (var 200:e drifttimme). Planerna kan begränsas till vissa månader, t.ex. att hängrännor bara rensas apr–maj och okt–nov. |
| **Arbetsordrar** | Arbetsordrar | Skapas automatiskt när en plan närmar sig (ledtid i dagar). Har checklista, status, prioritet, tid, kostnad, kommentar, förbrukade reservdelar och bifogade bilder och filer (t.ex. före/efter-bilder eller servicerapport). När en arbetsorder klarmarkeras räknas nästa tillfälle fram utifrån utförandedatumet. |
| **Felanmälan** | Felanmälan / avhjälpande underhåll (AU) | Ett enkelt formulär som fungerar bra i mobilen, där du kan ta ett foto på felet direkt med kameran. Felanmälningar kan också komma från Home Assistant, t.ex. från en läckagesensor. |
| **Reservdelar** | Lager | Lagersaldo, miniminivå och vilka objekt delen passar till. Saldot räknas ner när delen används i en arbetsorder. |

Första gången programmet startar visas en **startguide** där man väljer **Villa** (23 objekt, 29 planer), **Lägenhet** (12 objekt, 13 planer) eller **Börja tomt**. Man kan också återställa en säkerhetskopia från en annan dator. Mallarna är allmänna och går att ändra fritt. Med `SEED_TEMPLATE=villa` eller `lagenhet` läses en mall in direkt utan guide.

**Home Assistant är valfritt.** Utan HA fungerar allt utom sensorerna, notiserna och att-göra-listan i HA. Mätarställningar anges då för hand på objektet. HA-inställningarna syns först när man klickar på *Koppla Home Assistant…*.

**Säkerhetskopia:** under *Inställningar → Säkerhetskopia* sparar man allt, alltså databasen och alla bilder och dokument, i en zip-fil. Samma ställe används för att återställa. Det som fanns innan återställningen sparas i en undanmapp.

### Bilder och filer

- Bilder visas som miniatyrer och öppnas i storbild när du klickar. Bläddra med piltangenterna eller genom att svepa i mobilen.
- Stora mobilfoton krymps automatiskt till högst 2000 pixlar innan de laddas upp, vanligtvis från 5–10 MB till under 1 MB.
- Övriga filer, till exempel PDF, Word och Excel, visas som en lista. PDF öppnas i webbläsaren och övriga filer laddas ner.
- Största tillåtna filstorlek är 50 MB och kan ändras med `MAX_UPLOAD_MB`.

## Mobil och Android-app

Underhåll går att använda i telefonen när den är på samma wifi som datorn.

1. **Slå på mobilåtkomst:** gå till *Inställningar → Mobil* i Underhåll på datorn, eller använd ikonen vid klockan, och slå på **Mobilåtkomst**. Första gången frågar Windows om brandväggen. Välj *Tillåt* för privata nätverk.
2. **Installera appen:** ladda ner **Underhall.apk** från [Releases](https://github.com/sethha1/underhall/releases/latest) och installera den. Telefonen behöver tillåta installation från okänd källa. Det går också att använda telefonens webbläsare utan app.
3. **Parkoppla:** skanna QR-koden med appen eller med kameran. Koden gäller i 10 minuter och för en telefon. Parkopplade telefoner syns i listan och kan tas bort där.

**Bra att veta:**
- **Ikonen vid klockan:** Windows-programmet ligger kvar där när fönstret stängs, så att telefonen fortfarande når det. Avsluta via ikonen.
- **Starta med Windows:** slå på det under *Inställningar → Mobil* eller i ikonens meny, så är programmet alltid igång.
- **Hemifrån:** telefonen når bara datorn på hemnätverket. Med Tailscale eller liknande VPN på både dator och telefon går det också hemifrån.
- **Serverinstallation (Proxmox/Docker):** appen ansluter med adressen, till exempel `http://192.168.50.115:8090`. Parkoppling kan krävas genom att kryssa i *Kräv parkoppling* under Inställningar → Mobil.

Android-appen finns i `android/` och byggs automatiskt av GitHub Actions vid varje ändring. Den finns sedan under Releases. Windows-installationen byggs på samma sätt.

## Koppling till Home Assistant

**Från Underhåll till HA** (sker vid varje synk, var 5:e minut som standard):

- Sensorerna `sensor.underhall_forsenade`, `sensor.underhall_kommande` (inom 14 dagar), `sensor.underhall_oppna`, `sensor.underhall_felanmalningar`, `sensor.underhall_lagt_lager` och `sensor.underhall_nasta`. Listor över arbetsordrarna finns som attribut.
- Händelserna `underhall_ao_skapad`, `underhall_ao_forsenad` och `underhall_ao_klar`, som du kan använda i automationer för notiser.
- **Att-göra-lista (valfritt):** öppna arbetsordrar speglas till en lista i HA, t.ex. `todo.underhall`. Om du bockar av en uppgift i HA-appen klarmarkeras arbetsordern i Underhåll. Ni kan alltså bocka av saker direkt i telefonen.

**Från HA till Underhåll:**

- **Mätarvärden:** ange en HA-entitet på ett objekt, t.ex. skrivarens drifttimmar, värmepumpens kompressortid eller bilens mätarställning. Värdet hämtas vid varje synk. Mätarstyrda planer skapar en arbetsorder när intervallet har passerats.
- **Webhooks** (kräver API-nyckeln): `/api/ha/felanmalan`, `/api/ha/klar`, `/api/ha/matarstallning` och `/api/ha/synk`. Färdiga `rest_command` och exempelautomationer finns i `homeassistant/underhall.yaml`. Där finns också ett exempel med läckagesensor som skapar en akut felanmälan, och upprepade larm skapar inga dubbletter.

> Sensorer som skapas via HA:s REST-API försvinner när HA startar om, men de skapas igen vid nästa synk (inom några minuter). Skicka `rest_command.underhall_synk` vid HA-start om du vill att de kommer direkt.

## Installation på Proxmox

### Alternativ A: Docker (om du redan har en Docker-LXC/VM)

```bash
# Packa upp mappen på värden, t.ex. /opt/underhall
cp .env.example .env    # fyll i HA_URL, HA_TOKEN m.m. (eller gör det i programmet)
docker compose up -d --build
```

Öppna `http://<ip>:8090`. Data hamnar i `./data`.

### Alternativ B: Egen Debian-LXC utan Docker

1. Skapa en liten LXC i Proxmox (Debian 12, 1 kärna, 512 MB RAM och 4 GB disk räcker gott).
2. Kopiera in mappen (t.ex. med `scp`) och kör:

```bash
cd underhall
./install-lxc.sh
```

Programmet körs som systemd-tjänsten `underhall` på port 8090. Data ligger i `/opt/underhall/data`.

### Installera på valfri Windows-dator

Kör **Underhall-setup-<version>.exe**. Allt som behövs följer med, så datorn behöver inte ha Python.

- **Ingen admin:** installationen kräver inga administratörsrättigheter och hamnar i `%LOCALAPPDATA%\Programs\Underhall`.
- **Genvägar:** **Underhåll** läggs i Startmenyn och på skrivbordet. Programmet öppnas i ett eget fönster.
- **Data:** din data sparas per användare i `%LOCALAPPDATA%\Underhall\data`. Varje dator får sin egen databas.
- **Uppdatera:** kör en nyare setup-fil. Din data behålls.
- **Avinstallera:** via *Inställningar → Appar* eller `Avinstallera.exe`. Du får frågan om din data också ska tas bort.
- **Varning första gången:** Windows kan visa "Windows skyddade datorn", eftersom filen inte är kodsignerad. Klicka på *Mer information → Kör ändå*.
- **Port:** den installerade versionen använder port 48090 på den egna datorn.

Installationsprogrammet byggs på Linux med `windows/bygg-installer.sh`. Skriptet hämtar Windows-Python från conda-forge och paketen från PyPI, och bygger sedan med NSIS.

### Som app på Windows-datorn (för att testa)

1. Installera Python 3.11 eller senare, från Microsoft Store eller python.org.
2. Dubbelklicka på `installera-windows.bat`. Den installerar det som behövs och skapar genvägen **Underhåll** på skrivbordet och i Startmenyn.
3. Starta Underhåll från genvägen. Programmet öppnas i ett eget fönster, utan konsol och utan adressfält.

- **Stänga:** stäng fönstret. Servern stängs av automatiskt ett par minuter senare.
- **Starta igen:** startar du appen medan den redan är igång öppnas bara ett nytt fönster.
- **Data:** allt sparas i mappen `data` bredvid programmet. Den kan du flytta till Proxmox (`/opt/underhall/data`) om du vill behålla det du lagt in.
- **Fel:** loggen finns i `data\underhall.log`.
- **Ta bort:** radera genvägarna och mappen.

Vill du köra med ett synligt konsolfönster i stället finns `start-windows.bat` kvar.

## Kom igång

1. **Skapa en token i HA:** klicka på din profil, välj fliken *Säkerhet* och skapa en *Långlivad åtkomsttoken*.
2. **Gå till Inställningar i Underhåll** och fyll i HA-adressen och token. Klicka på *Testa anslutning* och sedan *Spara*.
3. **Valfritt:** skapa en att-göra-lista i HA (*Inställningar → Enheter och tjänster → Lägg till integration → Lokal att göra-lista*, namnge den "Underhåll") och välj den under Inställningar.
4. **Kopiera in `homeassistant/underhall.yaml`** som ett package, lägg API-nyckeln i `secrets.yaml` och byt ut IP-adressen och notify-tjänsten.
5. **Lägg in kortet** från `homeassistant/kort-instrumentpanel.yaml` på en instrumentpanel, eller lägg till hela programmet i sidomenyn: *Inställningar → Instrumentpaneler → Lägg till → Webbsida* med adressen `http://<ip>:8090`.
6. **Gå igenom planerna** och fyll i *Senast utförd* för det ni redan har gjort. Då hamnar nästa datum rätt. Ta bort det som inte finns hos er, till exempel sotning om ni inte har någon eldstad.

## Säkerhet

Programmet är tänkt att bara nås i ditt hemnätverk. Sätt `UI_PASSWORD` i `.env` om du vill ha lösenord på webbgränssnittet. Webhooks från HA kräver alltid API-nyckeln. Exponera inte porten mot internet. Använd VPN, t.ex. Tailscale eller WireGuard, om du vill nå programmet hemifrån.

## Säkerhetskopiering

Allt, både databasen och uppladdade dokument, ligger i mappen `data/`. Ta med den i Proxmox-backupen. Under Inställningar kan du också ladda ner databasen.

## Teknik

Python (FastAPI) och SQLite, med ett webbgränssnitt utan byggsteg (`app/static`). Programmet är anpassat för både mobil och dator och följer telefonens mörka läge.
