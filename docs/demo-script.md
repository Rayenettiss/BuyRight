# BuyRight demo script (8 to 10 minutes)

For the rehearsal and the live demo. Commands are for Windows PowerShell, from the repository root unless a `cd` says otherwise. No password is written in this repository: the demo account password is shared privately by the team (or register a fresh account during the demo).

Pitch in one sentence: BuyRight reads the shops you picked and tells you, for every product, whether it **fits your budget**, is **a stretch** or is **over budget**, and why. It never takes a payment: it sends you to the shop.

## 1. Prerequisites (do this the evening before, then again 30 minutes before)

1. **Docker Desktop is running**, then start Postgres and Qdrant:

   ```powershell
   docker compose up -d
   docker compose ps
   ```

2. **Database up to date.** The local database may be behind after a `git pull`: always run the migrations.

   ```powershell
   cd backend
   .venv\Scripts\Activate.ps1
   alembic upgrade head
   ```

3. **Seed the catalog** (3 shops, the categories, 16 sample products). It is safe to run again.

   ```powershell
   python -m scripts.seed_catalog
   ```

   The 16 sample products are only a safety net for the scan screen. Products shown on Discover, Results and Search come from real shop reads, so also do step 4.

4. **Fill the catalog with real products (needs internet, run it once the evening before).** It reads the 3 shops at the same time for 5 minutes and saves real products, prices and photos, so the demo also works offline afterwards.

   ```powershell
   python -m scripts.preload_shops --minutes 5
   ```

5. **Choose the scan mode** before starting the API, in the same PowerShell window:

   | Situation | Command | What it does |
   |---|---|---|
   | Internet at the venue (preferred) | `$env:SCAN_MODE = "live"` | The scan and the live search read the shops now. If a shop does not answer, its saved products are shown. |
   | No internet or flaky Wi-Fi | `$env:SCAN_MODE = "catalog"` | Never goes online. The scan uses the products saved by step 4. The live search is switched off (it shows saved products only) and "Add a shop by link" cannot read a new site. |

6. **Start the API and the web app** (two PowerShell windows):

   ```powershell
   # window 1, from backend, venv active
   uvicorn app.main:app --reload
   ```

   ```powershell
   # window 2
   cd frontend
   npm install
   npm run dev
   ```

   Check http://localhost:8000/api/v1/health/ready and open http://localhost:3000.

7. **Optional, SMTP.** Only needed to show the real password-reset email. Without `SMTP_HOST` the reset link is printed in the API window instead, which is enough for a demo. Optional too: `GEMINI_API_KEY` for the AI wording (see section 4).

8. **Close what can steal the show:** notifications, other tabs, the Next.js dev overlay badge (bottom left) if it is visible on the projector.

## 2. Demo account

- Existing demo user: `advice.demo@example.com`. The password is shared privately by the team. Do not type it on a projected screen: log in before the audience arrives, or use a password manager.
- Or register a fresh account during the demo (section 3, step 1). That is the best way to show the onboarding.
- Use one account for the rehearsal and keep the registration for the live show. Reset between rehearsals with section 5.

## 3. The flow

Times add up to about 9 minutes. Say the sentence in **Say**, do **Do**, and check **Expect**.

### Step 1. Onboarding (1 min 30)

- **Do:** open `/register`, create an account, then go through the 4 screens: Your profile, Incomes & expenses, Budget, Shopping preferences. On Budget, enter the money on hand, the payday day, the savings to keep and the maximum instalment (there is no default), then switch on "Use a monthly spending limit". On Shopping preferences, pick 3 or 4 categories and the 3 shops.
- **Say:** "We ask four short things: who you are, what you earn and owe, how much you can spend, and what you shop for. Every verdict comes from these numbers."
- **Expect:** a progress bar, each screen saved on Next, the scan starts at the end.

### Step 2. Scan screen with live finds (1 min)

- **Do:** stay on `/scan` while the shops are read.
- **Say:** "Each shop is read at the same pace as a person browsing, and finds appear while the scan runs. You can leave the page, the scan keeps going."
- **Expect:** a progress bar per shop, the LIVE indicator, product cards appearing with a "New" badge, then "Scan finished" with "See all results".
- **If it is empty or slow:** see section 4 (live scan offline).

### Step 3. Discover dashboard and verdicts (1 min 30)

- **Do:** open Discover (`/`). Point at the "Can spend now" figure, the three counters, then Top picks. Open Results (`/results`) and filter by verdict.
- **Say:** "Three verdicts only: Fits your budget, A stretch, Over budget. The verdict and the order are rule-based, never decided by the AI. When a product is over budget the card says what blocks it, for example the monthly limit or the money available."
- **Expect:** green, amber and red verdict badges, a blocker line on over-budget cards, the header chip showing what you can spend now.

### Step 4. Product page with AI advice and "Affordable from" (1 min 15)

- **Do:** open an over-budget or stretch product. Show the advice panel, "Affordable from", the instalment simulation ("Pay in instalments (simulation)"), then "Go to the shop".
- **Say:** "The AI only rephrases the explanation the rules already produced. It cannot change a verdict. 'Affordable from' tells you the date this product starts to fit if you wait for payday, and the simulation shows what each instalment plan would do to your monthly limit. BuyRight never pays: this button opens the shop."
- **Expect:** advice text, an "Affordable from" date with a sentence, a table of instalment plans (a simulation: the shop must offer the plan).

### Step 5. Search with filters and live scan (1 min 30)

- **Do:** open `/search`. Type `laptop`. In "What to search" show both choices: **New products** (search the shops now) and **Products already found** (what BuyRight already has). Choose New products, tick the shops, set an amount, press Search. Watch the live status, then the results: products read just now carry a "New" badge, the others are "Already found".
- **Say:** "New products reads the shops live for your words, at most 3 shops per search. Already found is instant because it only uses what we saved."
- **Show "Add a shop by link":** open the "Add a shop by link" panel in Shops, paste a shop website, press "Add shop". BuyRight reads a few product pages as a safe trial and only adds the shop if it works. (Needs internet and `SCAN_MODE=live`: skip it otherwise.)
- **Expect:** a live status line with the shops being read, new products appearing, "Not read live: ..." for shops left out.

### Step 6. Natural-language constraints as chips (45 s)

- **Do:** in the search box type a sentence, for example `laptop for school under 1500 DT, 16GB RAM, not Lenovo`, then press Search.
- **Say:** "Free text becomes editable chips under the box: product, maximum price, brands to keep or avoid, specs. You can click the price chip to change it or press the cross to remove a chip. The AI only structures what you wrote; the filtering stays rule-based."
- **Expect:** a "What we understood" row of chips. Edit the price chip and see the list change. Without Gemini the price parser still produces the price chip.

### Step 7. Wishlist boost and the price-drop bell (1 min)

- **Do:** on 2 or 3 products press "Save to wishlist", then open `/wishlist`. Go back to Discover.
- **Say:** "Saved products also teach the ranking: similar items move up (the verdict stays the same, only the order changes). And if a saved product drops in price or comes back in stock, the bell in the header tells you."
- **Show the bell live:** run this in a PowerShell window (it lowers one saved product's price by 100 DT, section 5 restores it), then click the bell or refresh:

  ```powershell
  docker compose exec -T db psql -U buyright -d buyright -c "UPDATE product_offers SET price = price - 100 WHERE id = (SELECT MIN(o.id) FROM product_offers o JOIN wishlist_items w ON w.product_id = o.product_id JOIN users u ON u.id = w.user_id WHERE u.email = 'advice.demo@example.com');"
  ```

- **Expect:** the bell shows an unread count, and the notice reads "Price drop: <product name>" with the new and the old price. Clicking it opens the product.

### Step 8. Wallet and the header spend chip (1 min)

- **Do:** open `/wallet`. Add a top-up, then an expense, then an instalment. After each, look at the "Available to spend" card and the chip in the header.
- **Say:** "The wallet is the money you really have. Savings are a reserve inside it and are never spent. An instalment counts against the monthly limit only in the month it is paid. Every operation updates the verdicts at once."
- **Expect:** the summary cards and the header chip change together, the new line appears in "Recent operations", Undo removes it.
- **Payday logic (talk-through, 20 s):** "On the salary day the wallet receives what is left of the income after the fixed expenses and the active instalments, never below zero, and only once per month. A 'Salary added to your wallet' notice appears in the bell." To show it live, use a throwaway account (section 5 cannot undo it): set the payday day in Settings, then from `backend`: `python -m scripts.run_payday_deposits --date <a date on or after next payday, YYYY-MM-DD>`.

### Step 9. Settings (45 s)

- **Do:** open `/settings` and go through the tabs: Budget & limit (monthly limit, fixed or percent), Shopping preferences (categories, shops), Notifications (price drop, back in stock, payday switches), Account.
- **Say:** "Everything from the onboarding can be changed here, and the verdicts follow immediately. Notifications can be switched off one by one."
- **Delete account:** in the Account tab show "Delete your account". Open the confirmation, then press Cancel (do not delete the demo user). On a throwaway account you can enter the password to show that everything is erased.
- **Expect:** each tab saves with a confirmation message.

### Step 10. Search history (30 s)

- **Do:** open `/search/history`, open one past search, then press the refresh icon ("Search again").
- **Say:** "Every search is saved with the products found and the price of that day. Search again reruns it with today's prices and verdicts."
- **Expect:** the list of searches, a detail page, fresh results after "Search again".

## 4. If something fails during the demo

| What fails | What you see | What to do (and what to say) |
|---|---|---|
| **Gemini is off or slow** (no key, no quota, timeout) | The product advice and the chips still appear, with a fixed template sentence instead of the AI wording. | Nothing to fix. Say: "Without the AI we show the template explanation; the verdict is identical because the rules decide it." The price chip still comes from the built-in price parser. |
| **Live scan offline** (venue Wi-Fi down, shop blocks us, a shop is slow) | The scan or search says "Live scan unavailable" or "Not read live", and shows the products already saved. | Say: "When a shop cannot be reached we fall back to what we saved." For the next run, restart the API with `$env:SCAN_MODE = "catalog"` (never goes online). Needs `python -m scripts.preload_shops` to have been run once with internet. |
| **Shop blocked in a restricted network or sandbox** ("Add a shop by link" fails, or a shop returns nothing) | An error under the link field, or a shop marked as not read. | Skip "Add a shop by link" and use the 3 shops already listed. Say that the trial read is a safety check and that a failed read never adds the shop. |
| **Empty Discover or Results** | "Start your first scan" or "No products yet". | Go to `/scan`. If it stays empty, the saved catalog is empty: run `python -m scripts.preload_shops --minutes 5` online, or check that onboarding Shopping preferences has shops and categories. |
| **API is down or restarting** | A card says the BuyRight server cannot be reached, with a retry button and "Sign out". | Press the retry button. If the window is closed, restart `uvicorn app.main:app --reload` from `backend`. The page recovers on its own. |
| **API refuses to start** | The window prints the `alembic upgrade head` command. | Run it from `backend`, then start the API again. |
| **Login fails** (rate limit: 5 attempts a minute) | "Too many attempts". | Wait one minute, or register a new account. |
| **No email** (reset password) | Nothing arrives. | SMTP is optional: the reset link is printed in the API window. Copy it from there. |

## 5. Reset between rehearsals

Resets the demo user's wishlist, notifications and search history, and restores the price lowered in step 7. The account, the wallet and the setup stay as they are.

```powershell
docker compose exec -T db psql -U buyright -d buyright -c "UPDATE product_offers SET price = price + 100 WHERE id = (SELECT MIN(o.id) FROM product_offers o JOIN wishlist_items w ON w.product_id = o.product_id JOIN users u ON u.id = w.user_id WHERE u.email = 'advice.demo@example.com');"
docker compose exec -T db psql -U buyright -d buyright -c "DELETE FROM notifications WHERE user_id = (SELECT id FROM users WHERE email = 'advice.demo@example.com');"
docker compose exec -T db psql -U buyright -d buyright -c "DELETE FROM wishlist_items WHERE user_id = (SELECT id FROM users WHERE email = 'advice.demo@example.com');"
docker compose exec -T db psql -U buyright -d buyright -c "DELETE FROM search_history WHERE user_id = (SELECT id FROM users WHERE email = 'advice.demo@example.com');"
```

Run the first command before the two `DELETE` on the wishlist (it needs the wishlist to find the product), and only if you ran the price drop.

Manual steps for what the SQL does not cover:

- Wallet operations: press Undo on each line of `/wallet`. An automatic salary deposit also changed the balance: use a throwaway account for it instead of undoing it.
- Setup (profile, budget, shops): change it back in `/settings`.
- Scan: nothing to reset, a new scan can be started from `/scan` ("Edit my shops", then "Rescan selected shops").
- For a perfectly clean start, register a new account and keep the demo user for the safe flows.

## 6. Rehearsal checklist

Timings (total 9 minutes, 1 minute spare):

| Step | Minutes |
|---|---|
| 1 Onboarding | 1:30 |
| 2 Scan | 1:00 |
| 3 Discover and verdicts | 1:30 |
| 4 Product page | 1:15 |
| 5 Search, live scan, add a shop | 1:30 |
| 6 Constraint chips | 0:45 |
| 7 Wishlist and bell | 1:00 |
| 8 Wallet and payday | 1:00 |
| 9 Settings and account | 0:45 |
| 10 History | 0:30 |

Before the audience arrives:

- [ ] `docker compose ps` shows `db` and `qdrant` running.
- [ ] `alembic upgrade head` ran after the last `git pull`.
- [ ] `python -m scripts.seed_catalog` and, with internet, `python -m scripts.preload_shops --minutes 5` ran.
- [ ] `SCAN_MODE` chosen (`live` with internet, `catalog` without) and the API restarted after setting it.
- [ ] http://localhost:8000/api/v1/health/ready answers, http://localhost:3000 loads.
- [ ] Logged in as the demo user in one window (password from the team, not typed in front of the audience), a second private window ready for `/register`.
- [ ] Reset from section 5 done, the bell shows no unread notice.
- [ ] Browser zoom at 100 percent, bookmarks bar hidden, notifications off.

Widths to show:

- **1280 projector** for the whole flow.
- **375 phone** for 30 seconds at the end (browser device mode, or a real phone on the same network): open the menu, show the header with search, bell and spend chip, then Discover and a product page. Say that every page works at 375, 768 and 1280.
