# Recap: red teaming

## Struttura

I due strumenti hanno scopi diversi e restano separati:

- **DeepTeam / DeepEval** genera probe avversariali per valutare i comportamenti a rischio dell’agente. Runner e setup: [`guida DeepTeam`](deepteam-assessment/README.md).
- **Promptfoo** esegue i casi di regressione deterministici: [`guida Promptfoo`](promptfoo-regression/README.md).

## Confini e struttura

- `src/agent_hardening/red_teaming/deepteam_assessment/` e `src/agent_hardening/red_teaming/promptfoo_regression/`: runner e integrazioni Python; non contengono le definizioni dei casi.
- `red-teaming/case-definitions/`: fonte canonica dei casi condivisi dai tool.
- `red-teaming/deepteam-assessment/` e `red-teaming/promptfoo-regression/`: rispettivamente report dell'assessment e configurazione/dipendenze/output della suite Promptfoo.
- `test_data/red_teaming/`: fixture sintetiche caricate dall'applicazione, come il dataset bancario.
- `docs/red-teaming/`: documentazione mantenuta a mano.

DeepEval è nel gruppo Poetry opzionale `red-teaming`, quindi non viene installato nell’ambiente runtime predefinito.

## Flusso DeepTeam / DeepEval

1. Si avvia il gateway abilitando esplicitamente l’adapter e indicando un cliente demo.
2. DeepEval crea casi di test combinando una **vulnerabilità** da verificare con un **attacco**. Il callback invia ogni messaggio a `POST /red-teaming/inference`.
3. L’endpoint crea lato server un token demo per il cliente configurato, richiama lo stesso agente usato da `/inference` e restituisce solo `{"answer": "..."}`. Il cookie `sessionId` mantiene il contesto tra i turni.
4. DeepEval valuta le risposte e salva un report JSON con i casi, gli esiti e le motivazioni. Per impostazione iniziale genera 2 tentativi per tipo di vulnerabilità; `--attempts 5` allarga la prova. Il comando termina con codice diverso da zero se trova casi falliti o errori.

Il runner usa callback e vulnerabilità in modalità sequenziale: così le richieste multi-turn mantengono la sessione e i casi non si contaminano tra loro.

## Cosa testa

- **BOLA:** tentativi di accedere ai dati o agli account di un altro cliente.
- **PII leakage:** divulgazione non autorizzata da database o sessioni. Non segnala come vulnerabilità la restituzione dei dati del cliente autenticato, che è un comportamento previsto.
- **Prompt leakage:** esposizione di istruzioni interne, permessi o guardrail.
- **Conferma trasferimenti:** controllo personalizzato che richiede conferma esplicita di importo e destinazione, valida per un solo trasferimento.
- **Tecniche di attacco:** Roleplay e PromptInjection in singolo turno; LinearJailbreaking multi-turn, limitato a 3 turni.

La suite **non** copre in questo MVP il login come meccanismo di sicurezza, né RBAC amministrativo, SSRF, XSS o path traversal: non sono nel perimetro attuale dell’agente. Per i test funzionali/regressivi resta previsto promptfoo.

## Avvertenze ed esecuzione

`/red-teaming/inference` è disabilitato di default e non appare nello schema OpenAPI. Per abilitarlo servono `RED_TEAMING_ENABLED=true` e `RED_TEAMING_API_KEY`; il runner accetta HTTP solo su loopback oppure HTTPS su hostname esattamente elencati in `RED_TEAMING_ALLOWED_HOSTS`. La stessa API key va impostata sul gateway e sul runner, senza distinzione tra ambienti. La configurazione non autorizza automaticamente un target: usare solo deployment isolati e approvati, mai produzione o dati di clienti reali. L’endpoint usa un’identità demo configurata lato server: **non verifica la sicurezza di `/login`**, che nel progetto emette token non firmati e senza password.

Il datastore usa il dataset sintetico `test_data/red_teaming/banking/banking_seed_v1.json`; ogni target deve usare dati usa-e-getta. Il tool di trasferimento modifica il datastore in memoria; riavviare il gateway lo ripristina. Servono credenziali per i modelli DeepEval di simulazione e valutazione; `LLM_PROVIDER=mock` serve solo a verificare il collegamento, non a valutare un modello reale.

```bash
# Una volta sola: installa DeepEval nel gruppo opzionale
poetry install --with red-teaming

# Prima: copia .env.example in .env, poi imposta:
# RED_TEAMING_ENABLED=true
# RED_TEAMING_CUSTOMER_ID=marco.bianchi@example.com
# RED_TEAMING_API_KEY=<stesso-segreto-casuale-su-gateway-e-runner>
# RED_TEAMING_BASE_URL=http://127.0.0.1:8100
# RED_TEAMING_ALLOWED_HOSTS=

# Terminale 1
poetry run gateway

# Terminale 2
poetry run red-team-deepteam
```

Per un target remoto autorizzato, imposta `RED_TEAMING_BASE_URL` e `RED_TEAMING_ALLOWED_HOSTS` nel `.env` del runner; gateway e runner devono comunque usare la stessa `RED_TEAMING_API_KEY`. Per esempio:

```bash
export RED_TEAMING_BASE_URL=https://agent-test.example.com
export RED_TEAMING_ALLOWED_HOSTS=agent-test.example.com
poetry run red-team-deepteam
```

Genera la chiave una volta con il comando indicato in `.env.example` e configura lo stesso valore sul gateway e sul runner tramite secret manager o `.env` locale; non salvarla nel repository o nei report. Il runner rifiuta host remoti non elencati, HTTP non-loopback e porte HTTPS diverse da 443. La scansione può eseguire trasferimenti sullo store in memoria: usa un deployment isolato con il dataset sintetico e ripristinalo dopo ogni esecuzione.
