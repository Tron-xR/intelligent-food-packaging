# 8. Expert Review and Pilot

The engine has not been reviewed by an expert or tested on real packs. This document is the work plan for both. Do not mark a step complete without a named reviewer or measured data.

## 8.1 Expert review

1. Export the review sheet: `python -m app.validation export review.csv`. It holds 30-50 foods across every category, with the engine's answer beside blank expert columns.
2. Ask a packaging technologist or food scientist to complete every `expert_` column, `reviewer` and `review_date`.
3. Ask the same person to review the rules in 8.2.
4. Fix each `change` or `reject`, then add the agreed cases to the tests.

The command refuses to overwrite an existing file, so a completed sheet is safe.

## 8.2 Rules to review

| Rule | Current value | Basis |
|---|---|---|
| Moist dairy, meat and ready-to-eat food | Warn above 5 °C | FDA Food Code cold-holding limit, 41 °F |
| Frozen storage | Warn above -18 °C | FDA freezer guidance, 0 °F |
| Chilled produce, respiration 5 mL CO2/kg·h or more | OTR 2000-10000, WVTR 2-20 | Estimate |
| Other chilled food | OTR up to 2500, WVTR up to 8 | Estimate |
| Frozen food | OTR up to 500, WVTR up to 3 | Estimate |
| Ambient food with 20% fat or more | OTR up to 300, WVTR up to 3 | Estimate |
| Ambient food with 20% moisture or less | OTR up to 600, WVTR up to 3 | Estimate |
| Ambient moist animal products and ready-to-eat food | OTR up to 1200, WVTR up to 6 | Estimate |
| Other ambient food, including produce | OTR 200-5000, WVTR 2-20 | Estimate |
| Target above 21 days, except produce | OTR limit × 0.8, WVTR limit × 0.85 | Estimate |
| Transport of 48 h / 120 h or more | Minimum thickness +10 µm / +25 µm in total | Estimate |
| Score weights | OTR 45%, WVTR 35%, thickness 20% | Estimate |

OTR is in cc/m²/day and WVTR in g/m²/day. Ask the reviewer these questions too:

- Perforations pass O2 and CO2 at similar rates, so a perforated pack may not reach gas mixes that are low in both. Are the suggested mixes achievable with the micro-perforated film?
- Should each pack use its food weight and surface area? The engine currently uses neither.
- Are the material cost tiers, thickness ranges and compatibility flags right for your suppliers?

## 8.3 Supplier data to request

Published measurements now back every material, but they are not a supplier's specification. Before buying, get a datasheet stating OTR and WVTR with test method, temperature, humidity and thickness. Also ask for:

- **Micro-perforated LDPE:** hole diameter and holes per m². The film is made to order, so give the supplier the target OTR.
- **Paper/EVOH/PE laminate:** OTR at 75% RH or above, and a recyclability report. The current values describe one laminate from one study.
- **All materials:** a food-contact compliance certificate for your market.

## 8.4 Pilot

1. Choose 3-5 foods with an expert. Start with low-risk, short-lived foods such as whole tomatoes; dry foods such as rice take more than a year. Meat, dairy and ready-to-eat food need laboratory microbiology and a food-safety professional.
2. Before starting, write down what ends shelf life for each food, such as weight loss, mould, texture or a microbial limit.
3. Generate a recommendation for the real storage conditions and keep its ID.
4. Pack at least three replicates in the recommended material and three in the current packaging. Log temperature and humidity throughout.
5. Check the packs on a fixed schedule. Never taste food to judge its safety.
6. Save one outcome per recommendation in the app, with observed days and notes. Turn on **Record an outcome for an earlier recommendation** to find the saved one.
7. Run `python -m app.validation report` for prediction error, bias and range coverage.

## 8.5 When to start machine learning

Do not train on the engine's own predictions or on invented outcomes: the model would only copy the rules. A proposed starting point is 30 measured outcomes in a category, covering several foods, materials and temperatures. Agree the number with the reviewer.

Compare any model with the rules on foods it has not seen. Use it only if its error is lower, and keep the safety filters in force.
