# Categories

Use exactly these names in the `category` field. `scripts/analyse.py` uses the
keyword hints below when a transaction has no category; an agent that knows the
merchant better should set the category itself.

| Category | Typical merchants and keyword hints |
| --- | --- |
| Food & Dining | Swiggy, Zomato, restaurants, cafes, Starbucks, McDonald's, Domino's, bakery |
| Groceries | BigBasket, Blinkit, Zepto, DMart, Reliance Fresh, supermarket, Walmart, Tesco |
| Shopping | Amazon, Flipkart, Myntra, Ajio, Nykaa, retail stores, electronics |
| Transport | Uber, Ola, Rapido, metro, fuel, petrol, HPCL, BPCL, IOCL, Shell, parking, FASTag, toll |
| Travel | Airlines (IndiGo, Air India, Delta …), MakeMyTrip, Booking.com, Airbnb, hotels, IRCTC |
| Utilities | Electricity (BESCOM etc.), water, gas, broadband, Airtel, Jio, Vi, mobile recharge, DTH |
| Subscriptions | Netflix, Spotify, Prime, Hotstar, YouTube Premium, Apple, Google One, iCloud, ChatGPT, Claude, Adobe, gym memberships |
| Housing | Rent, maintenance, society charges, home loan EMI, property tax |
| Health | Pharmacy, Apollo, 1mg, PharmEasy, hospital, clinic, diagnostics, insurance premium (health) |
| Education | School or college fees, courses, Udemy, Coursera, books |
| Entertainment | BookMyShow, PVR, INOX, gaming, events |
| Personal Care | Salon, spa, Urban Company (beauty) |
| Insurance | LIC, term or vehicle insurance premiums |
| EMI & Loans | EMI, loan repayment, NBFC debits (Bajaj Finance etc.) |
| Investments | SIP, mutual funds, Zerodha, Groww, stocks, FD, RD, PPF, NPS |
| Transfers | UPI or NEFT/IMPS/RTGS to individuals, self-transfers, wallet loads |
| Cash | ATM withdrawals |
| Fees & Charges | Bank charges, annual fee, late payment fee, finance charges, interest, GST on fees, forex markup, surcharge, SMS charges |
| Income | Salary, interest credit, dividends, refunds, cashback, reversals (credits only) |
| Card Payment | Payment received on a credit card, or a bank debit that pays a card bill |
| Other | Anything that doesn't fit |

## Notes
- **Transfers to people** (UPI to a named person) are often rent, help or splits. Keep them as `Transfers` unless the narration or the user says what they are.
- **Card Payment** rows are excluded from spending totals so a card bill paid from the bank isn't counted twice.
- **Income** and other credits are excluded from spending totals.
- Ask the user to recategorise anything large in `Other` or `Transfers` before giving savings advice, since those buckets hide real spending.
