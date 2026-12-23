# Trading Bot — Start her (ny session)

## Optimering 2026-06-09 — nye invarianter (læs før ændringer)
- **data.json er slank.** `trades[]` indeholder kun `{verdict, confidence, summary}`
  — IKKE bull/bear eller investment_plan. Den fulde begrundelse ligger i
  `decisions/DATO.json`; dashboardets handelsmodal henter den on-demand. Tilføj
  ikke tunge felter tilbage til trades. `paper_trader.slim_trades()` håndhæver det.
- **Eneejer-skrivning:** `paper_trader.py` ejer portfolio/cash/positions/history/
  trades. `sync_dashboard.py` skriver KUN afledte felter (stocks, benchmarks,
  sector_exposure_pct, latest_decisions) og tilføjer kun dagens history-punkt hvis
  det mangler. Lad være med at lade dem skrive de samme felter.
- **github_store** har retry + 409-håndtering; `get_json(..., raise_on_error=True)`
  bruges på kritiske reads så en transient fejl ikke handler mod tom state.
- **fetch_history.py** er inkrementel (fuld genhentning mandag/manuel trigger).
- **requirements.txt er pinnet** — opdater bevidst og test via manuel workflow-trigger.
- **Sikkerhed:** hardcode ALDRIG PAT i rutine-prompts (nogle gør det stadig —
  bør roteres og sættes som env/secret).

## Skrivevej for rutiner (siden 2026-12-17)
GitHub MCP-værktøjet (`mcp__github__*`) forsvandt fra rutine-sessionerne 2026-11-30,
og alle rutiner stod stille. Rutiner pusher nu KUN dagens outputfiler til deres egen
`claude/*`-branch; `land_routine_output.yml` + `scripts/land_output.py` validerer og
lander dem på main (aldrig data.json eller kode). Landede decisions trigger
`execute_decisions.yml`. Test: `python scripts/land_output.py --selftest`.

## VIGTIGT: Filstruktur
Al kode ligger **udelukkende på GitHub** — også denne fil, som ikke findes i den lokale mappe.

| Hvad | Hvor |
|------|------|
| GitHub repo | `Poulsen4988/trading-bot-dashboard` |
| Dashboard | https://poulsen4988.github.io/trading-bot-dashboard/ |
| Credentials (.env) | `C:\Users\andre\Mit drev\Claude\.env` |

Fra en lokal session (gælder ikke rutiner, se "Skrivevej for rutiner"): læs og skriv filer
via GitHub API (Contents API med SHA). Token: DASHBOARD_PAT i `.env`.

---

## Filer
| Fil | Formål |
|-----|--------|
| `watchlist.py` | Eneste kilde til C25-symboler — importer altid herfra |
| `scripts/fetch_prices.py` | Henter priser + nøgletal + earnings-dato + benchmarks → `prices/latest.json` + `prices/benchmarks.json` (GitHub Actions) |
| `news.py` | Henter nyheder → `knowledge/*.json` (GitHub Actions) |
| `screener.py` | Screener alle C25-aktier → `screening/DATO.json` |
| `analyst.py` | Tier-baseret analysegrundlag (deep + scan på alle 25) til analyse-rutinen |
| `decision_prep.py` | Bygger beslutningspakke (portefølje + analyse + ATR-sizing) til handels-rutinen |
| `paper_trader.py` | Læser `decisions/DATO.json`, eksekverer mekanisk, beregner realiseret P&L, opdaterer `data.json` |
| `sync_dashboard.py` | Bygger stocks-data + benchmark-historik + sektoreksponering + pusher dashboard til GitHub Pages |
| `kb_review.py` | Analyserer videnbase for duplikater/stale/low-value items (input til KB Cleanup-rutinen) |
| `trade_review.py` | Læringsloop: post-mortem på hver lukket handel (thesis vs. udfald) → `lessons.json`. Kører i execute_decisions-workflowet efter paper_trader. Findes også som `us/trade_review.py` |
| `github_store.py` | Scripts' læsning/skrivning af repo-filer. Med token (GitHub Actions): via GitHub API. Uden token (rutiner): lokalt i den klonede repo |
| `prices/latest.json` | C25-priser — opdateres automatisk af GitHub Actions |
| `prices/benchmarks.json` | Benchmark-priser (^OMXC25, EUNL.DE) — opdateres af GitHub Actions |
| `knowledge/<symbol>.json` | Videnbase per selskab (nyheder) |
| `knowledge_cleanup_reports/DATO.json` | Rapport fra KB Cleanup-rutinen |
| `screening/DATO.json` | Screener-output fra analyse-rutinen |
| `analysis/DATO.json` | Tier-baseret bull/bear-analyse (alle 25) — input til `decision_prep.py` |
| `decisions/DATO.json` | AI-beslutninger — input til `paper_trader.py` |
| `data.json` | Dashboard-data (portfolio, trades, stocks, benchmarks, sector_exposure_pct, latest_decisions) |
| `lessons.json` | Læringsloop-output: én lesson pr. lukket handel (antagelser vs. udfald, thesis-dom) + aggregeret statistik (win rate, per sektor). `decision_prep.py` sender stats + seneste 10 med til handels-AI'en som `track_record` |

## Claude Code Routines
Kører som "Remote" på Anthropic-infrastruktur — PC behøver ikke være tændt.
Repo er automatisk cloned og tilgængeligt i rutinen — scripts kan køres direkte med `python script.py`.

| Navn | Tid (CET) | Trigger ID | Job |
|------|-----------|------------|-----|
| Trading Bot - Analyse | ~09:15 hverdage | `trig_01JipAUsb9pcQqLDVuGX9MzK` | `screener.py` → `screening/DATO.json`, `analyst.py` + tier-baseret bull/bear-analyse på alle 25 → `analysis/DATO.json` |
| Trading Bot - Handel | ~10:45 hverdage | `trig_01MwB6pNkZRedHNBQFA8TmGK` | `decision_prep.py` (med ATR-sizing) → AI beslutter BUY/SELL/HOLD → `decisions/DATO.json` → push. Derefter eksekverer `paper_trader.py` i GitHub Actions → `data.json` |
| Trading Bot - KB Cleanup | ~10:00 søndag | `trig_01RzzPw66pgDaqSCYemgsncq` | `kb_review.py` → AI gennemgår videnbase, fjerner KUN unødige (duplikater/low-value), skriver `knowledge_cleanup_reports/DATO.json` |

**Arkitektur:** AI-rutinen træffer ALLE handelsbeslutninger. `paper_trader.py` er dumb executor — ingen hardcodede regler.
**Vigtigt:** Rutinerne afleverer KUN dagens outputfiler med `git push` til deres egen `claude/*`-branch (se "Skrivevej for rutiner"). De pusher aldrig til main, bruger aldrig force-push og skriver aldrig via api.github.com. Kør aldrig `fetch_prices.py` eller `news.py` — GitHub Actions håndterer det.
**Sikkerhed:** Hardcode aldrig PATs i rutine-prompts. Rutiner kører uden token.

### Sådan læser og redigerer du rutinerne via API

Rutinerne er **ikke** i `~/.claude/scheduled-tasks/` — de er cloud-hosted og tilgås via `RemoteTrigger`-værktøjet.

**Trin 1:** Load værktøjet:
```
ToolSearch → query: "select:RemoteTrigger"
```

**Trin 2:** List alle rutiner (inkl. fuld prompt):
```
RemoteTrigger → action: "list"
```

**Trin 3:** Opdater en rutines prompt:
```
RemoteTrigger → action: "update" → trigger_id: "<ID>" → body: {
  "name": "...",
  "job_config": {
    "ccr": {
      "environment_id": "env_01NKM1bRZAkortPH3EDsuGbw",
      "events": [{
        "data": {
          "message": {"role": "user", "content": "<ny prompt>"},
          "parent_tool_use_id": null,
          "session_id": "",
          "type": "user"
        }
      }]
    }
  }
}
```

**Vigtige IDs** (se `C:\Users\andre\Mit drev\Claude\.env`):
- `ROUTINE_ENV_ID` — skal altid med i body ved update
- `ROUTINE_HANDEL_ID` — Trading Bot - Handel trigger
- `ROUTINE_ANALYSE_ID` — Trading Bot - Analyse trigger
- `ROUTINE_KB_CLEANUP_ID` — Trading Bot - KB Cleanup trigger (søndag)

## GitHub Actions
`fetch_data.yml` kører hver time (07-16 UTC, hverdage):
1. Henter priser + earnings-dato → `prices/latest.json`
2. Henter benchmarks (^OMXC25, EUNL.DE) → `prices/benchmarks.json`
3. Henter nyheder → `knowledge/*.json`
4. Kører `sync_dashboard.py` → opdaterer `data.json` med priser, nyheder, benchmarks, sektoreksponering, dagens beslutninger
5. Committer og pusher til GitHub

Kan trigges manuelt via gh API:
```
gh api -X POST repos/Poulsen4988/trading-bot-dashboard/actions/workflows/fetch_data.yml/dispatches -f ref=main
```

## C25-watchlist
Se `watchlist.py` på GitHub — eneste autoritative kilde.
