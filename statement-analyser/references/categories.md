# Categories

Use exactly these names in a `category` field or a rule. Keyword rules in
`scripts/sa_core.py` assign them when a transaction has none. They cover common Indian
merchants first, then US, UK, EU, UAE and Singapore ones. Rules the user saves (`finance.py rule add`) take precedence over keywords.

| Category | Typical merchants and keyword hints |
| --- | --- |
| Food & Dining | Swiggy, Zomato, EatSure, restaurants, cafes, Starbucks, McDonald's, Domino's · DoorDash, Uber Eats, Grubhub, Deliveroo, Just Eat, Talabat, GrabFood, foodpanda, Pret, Greggs, Chipotle |
| Groceries | BigBasket, Blinkit, Zepto, Instamart, DMart, JioMart, Reliance Fresh · Whole Foods, Trader Joe's, Kroger, Walmart, Costco, Instacart, Tesco, Sainsbury's, Asda, Aldi, Lidl, Carrefour, Lulu, Spinneys, FairPrice |
| Shopping | Amazon, Flipkart, Myntra, Ajio, Nykaa, Meesho, Croma, Decathlon, IKEA · Target, Best Buy, eBay, Etsy, Argos, Primark, Noon, Shopee, Lazada, Temu, Shein |
| Transport | Uber, Ola, Rapido, Namma Yatri, metro, fuel (HPCL, BPCL, IOCL, Shell), FASTag, toll, parking · Lyft, Careem, Grab, Bolt, TfL, Trainline, Salik, EZ-Link |
| Travel | IndiGo, Air India, Akasa, MakeMyTrip, Goibibo, Cleartrip, IRCTC, redBus, hotels, Airbnb, Booking.com · Emirates, Ryanair, easyJet, Expedia, Agoda, Marriott, Hilton |
| Utilities | Electricity (BESCOM, Tata Power, Adani…), water, gas, broadband, Airtel, Jio, Vi, recharge, DTH · Comcast, Verizon, AT&T, T-Mobile, British Gas, Octopus, BT, Sky, Virgin Media, DEWA, Etisalat, Singtel |
| Subscriptions | Netflix, Spotify, Prime, Hotstar, JioCinema, YouTube Premium, Google One, iCloud, Apple, ChatGPT, Claude, Adobe, Microsoft 365, Cult.fit, gyms · Hulu, Disney+, Max, Peacock, Audible, Duolingo |
| Housing | Rent, landlord, maintenance, society charges, NoBroker, MyGate, home loan, property tax · mortgage, council tax, HOA |
| Health | Pharmacy, Apollo, 1mg, PharmEasy, Netmeds, hospital, clinic, diagnostics, dental · CVS, Walgreens, Boots |
| Education | School or college fees, tuition, courses, Udemy, Coursera, books |
| Entertainment | BookMyShow, PVR, INOX, District, gaming, events · Ticketmaster, AMC, Odeon, Steam, PlayStation |
| Personal Care | Salon, spa, Urban Company, barber, Sephora |
| Insurance | LIC, health, term, vehicle insurance premiums, PolicyBazaar, Star Health, Niva Bupa, ACKO · GEICO, Aviva, AXA |
| EMI & Loans | EMI, loan repayment, Bajaj Finance, BNPL (Simpl, LazyPay, Klarna, Affirm, Afterpay, Tabby, Tamara) |
| Investments | SIP, mutual funds, Zerodha, Groww, Upstox, PPF, NPS, FD, RD · Vanguard, Fidelity, Schwab, Robinhood, ISA, 401k |
| Transfers | UPI, NEFT, IMPS, RTGS to people, PhonePe, GPay, Paytm · Zelle, Venmo, PayPal, Revolut, Wise, Faster Payments |
| Self Transfer | Between the user's own accounts: "to self", sweep in/out, own account |
| Cash | ATM withdrawals |
| Fees & Charges | Late payment fee, finance charges, interest debited, forex markup, GST/IGST on fees, minimum-balance penalty, annual fee, SMS charges, bounce charges |
| Income | Salary, interest credit, dividends, bonus, pension (credits only). Refunds, reversals and cashback are not income: they take the category of what was refunded (an Amazon refund is Shopping) and reduce it |
| Card Payment | Payment received on a card, or a bank debit paying a card bill |
| Other | Anything that doesn't fit |

## What counts as spending
- **Not spending:** `Income`, `Card Payment`, `Self Transfer`, `Investments`. Card bills paid from the bank aren't counted twice, and money moved or invested isn't "spent".
- **Refunds and cashback** (credits matching refund/reversal/cashback, or a credit you labelled with a spending category) reduce spending, in their merchant's category where it can be told.
- **Transfers to people** (UPI to a named person) count as spending, because they're often rent, household help or splits. Ask the user about large ones, then save a rule.
- Large `Other` or `Transfers` totals weaken the advice. Recategorise them before presenting savings ideas.
