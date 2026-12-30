# Manufacturing Runbook: Product Configurator

Change a choice on a fuel cell or a generator, and the configurator adds the parts it needs or refuses what does not fit.
Quote two generators, and the switchgear that joins them is added.

**Before you start:** [the org, the user and the app](manufacturing-demo-runbooks.md). If Configure stops with "We couldn't
show promotions because there's no active Promotions Rule Library.", the org was built before the fix, or somebody turned
the promotions settings on: see
[What's New](whats-new.md#open-the-configurator-on-an-org-you-already-built).

## 1. Fuel cell: a certificate adds its equipment

1. Make a quote for **Infinitech** and open **Browse Catalogs**: steps 1 to 3 of the [sales agreement
   runbook](manufacturing-sales-agreement-runbook.md#1-quote-the-parts). Change the catalog to **Power Management**, add one **Fuel Cell Power Module 700** and choose **Close**. **Expect** 2,390.
2. <a id="step-1-2"></a>In the arrow menu at the end of the line choose **Configure**. **Expect** the certificate "Non UL2200/CSA C22.2 certified"
   and the fuel type Hydrogen (H2).
3. <a id="step-1-3"></a>Set **Certificate** to **UL2200**. **Expect** three parts in the Summary and a total of 3,990. The **Info** button at the
   top holds the message "The right equipment for the UL2200 is automatically added for you".
4. <a id="step-1-4"></a>Set **Certificate** to **UL2200 & CSA C22.2**. **Expect** 3,370: the monitoring module is gone.
5. Set **Certificate** back to **Non UL2200/CSA C22.2 certified**. **Expect** 2,390 and no parts.
6. <a id="step-1-6"></a>Set **Fuel Type** to **Ammonia**. **Expect** 5,520, and **Certificate** is greyed out: only hydrogen can be certified.
7. <a id="step-1-7"></a>Choose **Save & Exit**. **Expect** three lines on the quote, 5,520 in all.

| Choice | Parts added | Total |
|---|---|---|
| Hydrogen, no certificate | none | 2,390 |
| Hydrogen, UL2200 | 2 Coolant Preheaters, 2 Startup Batteries, 1 Remote Monitoring Module | 3,990 |
| Hydrogen, UL2200 & CSA C22.2 | 2 Coolant Preheaters, 2 Startup Batteries | 3,370 |
| Ammonia | 1 Natural Gas Reformer, 1 Power Management System | 5,520 |

**Do step 5 before step 6.** While a certificate is chosen, **Fuel Type** offers only hydrogen.

**Two warnings also appear with UL2200; they are not faults.** They say that the quantity of the battery and of the
preheater cannot be edited: the certificate sets it.

## 2. Generator: UL 2200 stops at 600 volts

1. Make a second quote, change the catalog to **Power Management** and add one **FESBA Generator Set**. **Expect** a line for
   the generator and lines for its parts, chosen for you.
2. <a id="step-2-2"></a>On the generator's line choose **Configure**. On the **Application** tab set **FB_Voltage** to **277/480**. **Expect** a
   277/480 voltage connection and a 277/480 alternator in the Summary.
3. On the **Environment** tab set **Standards and Compliance** to **Listing-UL 2200**. **Expect** no message.
4. <a id="step-2-4"></a>Back on **Application**, set **FB_Voltage** to **2400/4160**. **Expect** the error "The UL 2200 standard covers stationary
   engine generator assemblies rated at 600 volts or less. Please select a lower voltage.", and **Save & Exit** greyed out.
5. Set the voltage back to **277/480**. **Expect** the error to go. Choose **Save & Exit**.

**Do not name a generator's parts or price ahead of the demo.** The model chooses the parts, and they can differ from one
generator to the next: two in the same quote had 23 and 25 parts [Measured: 2026-12-26, 264, ent-mfg harness build].

## 3. Two generators: the switchgear is added

1. <a id="step-3-1"></a>Make a third quote, change the catalog to **Power Management**, set the quantity of the **FESBA Generator Set** to 2, choose
   **Add**, then **Close**.

**Expect** two generator lines of quantity 1, each with its own parts, and one **PowerControl - Paralleling Switchgear** at
19,920 with three breakers: one for each generator and one for the load. Nobody chose it: more than one
FESBA Generator Set on a quote needs one.

On an amendment add a new generator line instead of raising the quantity: see
[the model's limits](../../datasets/constraints/README.md#limits).

## Good to know

- **You can open the configurator from the catalog too:** the gear beside **Add**.
- **In a build that also has the QuantumBit data,** QuantumBit Complete Solution and QuantumBit Q-Rack 750 open in it as well.
