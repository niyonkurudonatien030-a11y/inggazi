# Ingazi

A professional network with its own rules: profiles with evidence, connections that are proved by meeting or talking, audio and video calls, a feed with an end, opportunities that say the pay, messages, groups, events, courses, services and a Trust centre.

It now includes Hafi Connect's marketplace, identity check, SMS codes and data.

Python (Flask) + PostgreSQL. No outside script. English and Kinyarwanda, light and night, installable on a phone.

Ingazi has the kinds of features people expect from a professional network. Its name, design, words and code are its own, and it has no link with LinkedIn.

## 1. Put it on GitHub

Create an empty repository named `ingazi`, then in Termux (or any terminal):

```
unzip ingazi.zip
cd ingazi
git init -b main
git add .
git commit -m "Ingazi"
git remote add origin https://github.com/YOUR-NAME/ingazi.git
git push -u origin main
```

`render.yaml` must be at the top of the repository, not inside another folder.

## 2. Host it on Render

Render gives one free PostgreSQL database per workspace. Ingazi can share it with your other projects: its tables live in their own schema named `ingazi`.

1. Render > your database > **Connect** > copy the **Internal Database URL**.
2. **New** > **Blueprint** > choose the repository.
3. Paste the URL in `DATABASE_URL`. Press **Apply**.
4. Open **ingazi > Environment** and read `ADMIN_PASSWORD` and `DEMO_PASSWORD`.
5. Sign in as `admin`, choose your password, then open **My safety** and make your own 12-word key.

The region in `render.yaml` (`frankfurt`) must be the region of your database.

**Without Blueprint:** New > Web Service, build `pip install -r requirements.txt`, start `gunicorn wsgi:app --workers 1 --threads 8 --timeout 60`, then add the keys.

**Limits of the free plan.** A free database stops after 30 days, and Render deletes it 14 days later: make a backup before (part 7). A free website sleeps when nobody uses it, so the first page can take about a minute.

## 3. All the keys

| Key | What it does | Where the value comes from |
|---|---|---|
| `DATABASE_URL` | Connects to PostgreSQL | Your database > Internal Database URL |
| `SECRET_KEY` | Protects sign-in and seals the activity log. Do not change it later | Render generates it |
| `ADMIN_USERNAME` | The first person | `admin` |
| `ADMIN_PASSWORD` | The first password, changed at first sign-in | Render generates it |
| `FILE_KEY` | Encrypts identity files. Losing it makes them unreadable | The old `HAFI_FILE_KEY`, or a new long random text |
| `REQUIRE_ID` | `true`: people are checked before they publish, apply or write | You |
| `AT_USERNAME`, `AT_API_KEY`, `AT_SENDER` | SMS codes (optional) | Africa's Talking |
| `SIGHTENGINE_USER`, `SIGHTENGINE_SECRET` | AI-photo detection (optional) | Sightengine |
| `GEMINI_API_KEY` | AI Assistant, AI writing and AI feature requests with Google Gemini (optional) | Google AI Studio |
| `AI_API_KEY` | The same with Anthropic (optional, paid). Gemini is used when both are there | Anthropic Console |
| `AI_MODEL` | Another model name (optional). Empty: the usual one | |
| `TURN_URL`, `TURN_USER`, `TURN_PASSWORD` | Carries calls when strict mobile networks block a direct call (optional) | A TURN provider, or your own coturn server |
| `STUN_URL` | Helps two phones find each other. It sees their network address | Google's public server unless you change it |
| `MOMO_API_KEY`, `MOMO_API_USER`, `MOMO_SUBSCRIPTION_KEY`, `MOMO_BASE_URL`, `MOMO_ENVIRONMENT` | MTN MoMo (optional). Keys alone open nothing: an administrator opens it under Monetization | MTN MoMo developer portal |
| `VAPID_PRIVATE_KEY` | Signs alerts sent to phones (optional) | Leave empty: Ingazi makes one and keeps it in the database. Set it only to keep the same key in a new database |
| `DEMO_DATA` | `true` adds invented people | You |
| `DEMO_PASSWORD` | One password for all demo accounts | Render generates it, or you |
| `SHOW_DEMO_LOGINS` | `true` lists them on the sign-in page | You |

Never write real values in GitHub.

## 4. Try the demo

| What to try | Sign in as |
|---|---|
| Student with a profile, letters and an internship alert | `aline` |
| Confirm that a friend lost the account (Confirm a person) | `aline`, then `eric` |
| Employer who reads applications | `claudine` |
| A message that tries to steal money | `solange` |
| A wrong decision that was reversed | `david` |
| Moderators, appeals reviewer, recovery helper, checker | `mod1` `mod2`, `senior`, `helper`, `checker` |

**Try the recovery of Kevin:** open Sign in > "Recover an account", write the case code `R-DEMO00000001`. After two friends confirm, the case waits 24 hours, as it does for everyone.

**Start the real network:** Team > *Erase the demo*. It removes every account except yours.

## 5. Your blueprint, and what the app does

| Your rule | In the app |
|---|---|
| An attack is not the member's fault | *Protect my account*: other devices are signed out, the profile returns to the version before the attack, everything posted after is hidden, and publishing rests for 24 hours |
| More than one way back | 12-word key; two trusted people; a helper within 48 hours. All without signing in |
| A failed check is not proof of fraud | A refused case opens again with one new fact |
| Leave also when locked out | A recovery case can ask for the data or for closing |
| A thief must not use the recovery | 24 hours of waiting, and any signed-in device can stop it |
| Snapshots of every profile change | *Earlier versions of my profile* |
| The restriction ladder | Reminder, content hidden, pause, restriction, closed. Pauses end by themselves |
| Two people close an account | The second signature cannot come from the first moderator |
| Independent appeal | The app refuses a reviewer who took part. Each decision can be appealed once |
| Notice with six answers | What happened, rule, evidence, what you can still do, until when, how to appeal |
| Transparency | *How we decide* counts itself from the cases |
| Real connections | A code approved by both within 2 minutes, or a week of real talk (part 11). Everybody also says how they know each other |
| Evidence over status | Four steps: said, shown with work, confirmed by a person, confirmed by an organisation. A changed claim loses its confirmation |
| No fake jobs | Pay and a promised answer day are required. Words about fees, sure profit or passwords bring a checker |
| Pages wait, opportunities do not | A Page needs an account of 6 months, or an upgraded account. One person manages 3 at most. Any member can publish an opportunity at once, without a Page: they name the employer, the post says "Posted by a member", and a checker reads it before anybody sees it |
| Answer every applicant | Each organisation's page shows how often it answers in time |
| No endless feed | Newest first, with an end. Reactions are counted only for the writer |
| Commercial honesty | Every post says what the writer gains |
| No pay to win | Nothing to buy unless MoMo keys are set; then paid places are marked |

## 6. Not included, so that nobody is surprised

- **Email.** The app sends none. SMS works only with Africa's Talking keys. Alerts on the phone (Web Push) work without any key or paid service.
- **iPhone alerts** arrive only when Ingazi is added to the Home Screen (iOS 16.4 or later); Android Chrome shows them in the browser too.
- Group chats (conversations are between two people; groups have their own posts), passkeys, group calls, calls that ring when Ingazi is closed, advertising, paid accounts, a machine that ranks people.
- Virus scanning of files. The app checks the type and the size (5 MB).
- Files live in the database, and the free one holds 1 GB. Photos are made small on the phone first.

**Before real people join**

1. Staff members: at least two moderators, one appeals reviewer, one recovery helper, one checker. One person alone cannot run appeals.
2. **Pages need accounts of 6 months.** Opportunities do not wait: any member publishes them without a Page, and a checker reads each one first. So the checkers will be busy in the first months. Change `page_months` in `ingazi/words.py` if you want Pages sooner.
3. A lawyer reads the terms, the code of conduct and the privacy page. Rwanda's Law No. 058/2021 covers this data, and the database is outside Rwanda. Ask the National Cyber Security Authority (dpo.gov.rw).
4. Correct the draft words in `ingazi/kinyarwanda.csv`.
5. Ask somebody who knows security to test it.

## 6b. New in this version

| What | Where you see it |
|---|---|
| Opportunities without a Page | Opportunities > Publish > "Myself, without a Page". Your list: Opportunities > What I published |
| Answers to comments, and @names | Under every comment: Answer. Write @username in a post or comment: that member gets an alert |
| Forms in steps | Every long form: one or two questions, Next, then "Check your answers". Creating an account stays on one page. What you wrote stays in this tab until it is sent. Without JavaScript the whole form shows |
| Best candidates | Your Page > Opportunities > Best candidates. The points are in `ingazi/match.py`: skills 50, experience 20, place 10, preferences 20 |
| Job preferences | Opportunities > My preferences. A member can also leave the candidate lists there |
| Upgrade a member by hand | Staff members > Upgrade a member. It is written in the activity log |
| Services of a Page | Services > Offer a service > Who offers it. Photo and hours too |
| Market | Buy, Wanted, Deliverers, My orders, Sell. Brand, quality, quantity, up to 4 photos. The quantity goes down when the seller accepts |
| Deliverers | Approved identity first, then a checker approves in Listings and deliverers to check |
| Code of the buyer | Four numbers that close an order. Ingazi holds no money |
| Add staff members | Menu > Staff members (administrators only): add, change roles, remove. It asks for your password and is written in the activity log |
| Links, @names and #topics become links | In posts, comments and messages. Links of accounts younger than 7 days stay text |
| Photos and documents in messages | Messages > a conversation > Photo or document (5 MB). Only the two people can open it. A "Seen" mark under your last message |
| Alerts on the phone when Ingazi is closed | Notifications or Settings > "Alerts on this phone". The phone keeps its key; the push service sees only an encrypted message |
| Link previews | A shared profile, post, opportunity or Page shows a sentence and a picture in WhatsApp, Facebook, X and LinkedIn. Private words never go into a preview |
| More search results | 40 on a page, then "More results". Every word counts: "technician huye" finds technicians in Huye |
| Faster pages | 24 indexes; the unread check rests while the page is hidden |
| Space on the database | Staff members page: how many MB the files use, with a warning before 1 GB |
| Colours | Gradient buttons and frame, the same palette in light and night, white text at a contrast of 5.2:1 or more |

## 7. Backup

```
export DATABASE_URL="the External Database URL"
python tools.py backup
python tools.py restore ingazi-backup-DATE.json.gz     # into a new, empty network
python tools.py unlock USERNAME                         # removes the sign-in code of a lost phone
```

A backup holds private messages. Keep it locked, never in GitHub or WhatsApp.

## 8. Change it

| To change | Open |
|---|---|
| Types, limits, steps, roles | `ingazi/words.py` |
| Warning signs of fraud | `ingazi/rules.py` |
| Colours and fonts | `ingazi/static/css/style.css` |
| Public pages | `ingazi/templates/front.html`, `terms.html`, `rules.html`, `privacy.html`, `help.html` |
| One part of the app | The file with its name in `ingazi/routes/` |

Run on your computer: `pip install -r requirements.txt`, then `python wsgi.py` and open http://127.0.0.1:5001.
Test every rule: `python -m unittest discover tests`.

Fonts: Bricolage Grotesque and Instrument Sans, SIL Open Font License (`ingazi/static/fonts/OFL.txt`).

## 9. Move from Hafi Connect

1. In Hafi, close open reports, then download a backup (admin page) to get `hafi.db`. Stop using Hafi.
2. Deploy this version with `FILE_KEY` = your old `HAFI_FILE_KEY`, `DEMO_DATA=false`. Open the site once and sign in as `admin`.
3. Back up Ingazi (part 7). On your own machine:

```
pip install -r requirements.txt
export DATABASE_URL="the External Database URL"
export FILE_KEY="the old HAFI_FILE_KEY"
python from_hafi.py hafi.db            # dry run, changes nothing
python from_hafi.py hafi.db --apply
```

4. Delete the copy of `hafi.db`. Tell people: sign in with the old phone number or email and the same password.

| In Hafi Connect | In Ingazi |
|---|---|
| Accounts | Members, hidden from search until they choose otherwise |
| Job seeker profile | Headline, skills, experience, education |
| Service providers, bookings | Services, agreements (a completed one waits for the client to confirm) |
| Businesses, jobs, applications | Organisations, opportunities, applications |
| Enquiries, messages, blocks | Conversations, blocks |
| Marketplace, identity checks, documents | Market, identity checks (files stay encrypted) |
| Star ratings, saved items, adverts, featured and premium dates | The same |
| Payment records, reports, commission | Kept as records only |
| Admin accounts, old links | Not moved |

The pages added from Hafi are in English only; their Kinyarwanda words still need adding to `ingazi/kinyarwanda.csv`.

## 10. Documents, media, links, suggestions

- **My documents:** upload PDF, DOCX or photos (5 MB, 20 files). Private unless you make a link or attach one to an application.
- **CV and letter maker:** works free from your own words. With an AI key, the person can ask AI to write it. PDF uses Latin letters only.
- **Posts:** 4 photos, or 1 video (20 MB), audio (10 MB) or document (5 MB). Videos keep their hidden data (such as place), photos lose it.
- **Space:** files live in the database. A 1 GB database holds only about 50 videos of 20 MB. Before real use, buy more space or move files to object storage.
- **Outside links:** only the author can make one, and can stop it.
- **For you:** word matching on this server, with the reason shown. Each person can turn it off.

## 11. Real connections, calls and sleep

| Rule | Where to change it | File |
|---|---|---|
| Code or same network, both approve within 2 minutes, one use | `REAL["minutes"]` | `ingazi/routes/meet.py` |
| First 7 days: 3 days on which both talked, 3 times at least 30 minutes apart | `REAL` | `ingazi/bonds.py` |
| And 500 words together (100 each), or 3 calls with 15 minutes | `REAL` | `ingazi/bonds.py` |
| Signs of AI text | `STRONG`, `SOFT` | `ingazi/human.py` |
| Signs of a made voice | `listen` | `ingazi/static/js/call.js` |
| Sleep after 90 days, awake when both speak | `REAL["sleep_days"]` | `ingazi/bonds.py` |
| Pages: account of 6 months, 3 for each person. Opportunities: no wait, checker first without a confirmed Page | `LIMITS` | `ingazi/routes/jobs.py` |

`REAL` and `LIMITS` are in `ingazi/words.py`.

**What it can and cannot know**

- **AI text:** it finds phrases and marks that AI writers often leave. Text that was edited well passes, and text in Kinyarwanda is almost never flagged. A flag stops the counting and shows a reason. It never punishes.
- **AI voice:** the phone looks for a voice that never changes its tone together with perfect silence, or a virtual microphone. A good cloned voice passes. The phone makes this check, so a skilled person can change it. The server keeps the time itself.
- **Grammar:** it marks common mistakes in English. It gives advice and never stops a message, because no free checker knows Kinyarwanda well.
- **Same network:** mobile companies let many phones share one address. That is why the second person must type a number that the first one says aloud.
- **A code sent as a picture** within two minutes would work. The page asks people not to do it.
- **Calls** ring only while Ingazi is open on the other phone. Without TURN, some calls between two mobile networks do not connect.

**When you update an older Ingazi**, the new tables and columns are added at the first start. Existing connections stay, and their 90 days start on that day. Invitations that were waiting must now be proved. Make a backup first (part 7).

**Ending contact:** a conversation cannot be closed. **Block this person**, in the chat or on the profile, stops messages, calls and the connection. The person who blocked can unblock, and then the conversation continues. The call buttons are always at the top of a conversation; they are pale until the other person accepts.

**Get the app:** in a web browser every page shows one button, and its words say what it does. "Install the app": the browser is ready and installs with one press. "Download the app": on Android. The file is `ingazi/app/Ingazi.apk`; a newer one can be uploaded in Menu > Team work > App file and then goes first. "Get the app": a page with the steps for the device. Make the file at pwabuilder.com from the address of the website and upload its .zip. Keep that .zip private and safe: its key signs every later version.

**Pictures:** on a phone, every upload shows round buttons for what it accepts: Camera, Video, Gallery, Document and Audio. The profile picture and the cover have a camera button and save as soon as a picture is chosen.

**Videos and Shorts:** "Record a video" opens a camera inside Ingazi, one minute at most. A chosen video larger than 20 MB (up to 3 minutes) is made smaller on the phone first; it takes as long as the video. Every video of one minute or less also appears in Shorts (`/shorts`, a tab in Read posts). Videos are kept in the database, so watch its size: one minute is about 10 MB.

## Monetization

Menu > Team work > Monetization (administrators only). Nothing is preset: no price, currency, period, package or date. While the switch on the first page is off, nobody is stopped or asked to pay.

1. **Features:** choose a part of the app from the list, name it, and choose its rule: free for everyone, only with a package, or switched off for everyone. Limits, such as listings at one time, also have a free number.
2. **Packages:** make a package, choose its features, add prices (any currency, any number of days, weeks, months or years, or once), then put it on sale.
3. **Discounts:** a percent or an amount, with or without a code, days and a limit.
4. **Members:** give a package by hand, end one early, see bills, confirm a bank transfer.
5. **Payments:** every way to pay is closed. MTN MoMo and bank transfer are written. Airtel Money, Visa and Mastercard have a prepared place, and need a contract and the company's documents before their connection is written.
6. **Overview:** switch paid services on, now or from a day. The app refuses when a paid feature is in no package on sale.

The files: `ingazi/access.py` (who may use what, asked before every page), `ingazi/billing.py` (packages, prices, bills), `ingazi/payments.py` (one class for each payment company), `ingazi/routes/money.py` (the pages).

**A new payment company:** write one class in `ingazi/payments.py` with `start()` and `check()`, set `written = True`, and add its keys in Render. Billing, packages and the dashboard stay the same.

**A new feature:** write `@sellable("key", "Name", "POST")` above its page function. It then appears under Features by itself.

**Features written by an AI:** Monetization > New features. Save the request, let an AI write the code, put it on a branch, and ask GitHub for the test result. A review and an approval follow before a person merges it. Ingazi never runs AI code by itself. First add `github-tests.yml` to GitHub as `.github/workflows/tests.yml` through the website, because a normal Termux token may not push that folder. In GitHub, also protect the branch main, so that nobody can merge without the tests.

## Help and Kinyarwanda

- Every page has a **Help** button. It answers from `ingazi/static/help-data.json`, also while Bwiyando AI sleeps. Harder questions go to Bwiyando AI at the address in the key `HELP_AI_URL` (leave it out for https://bwiyandai.onrender.com; an empty value switches it off).
  Only the question is sent: no name, no account. "Contact the help desk" opens the page where a person answers.
- Red messages, error pages and the sign-in page have their own help buttons.
- `ingazi/kinyarwanda.csv` now holds the pages, alerts and messages. A `#` in a line stands for any number and a `*` for any words. The pages of Monetization and the names people write stay as they are. It is a draft: a fluent speaker should read it, and a lawyer the terms.
