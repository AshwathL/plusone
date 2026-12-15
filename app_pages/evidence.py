import streamlit as st

st.caption(
    "Where PlusOne's numbers come from, and how sure we are. These are starting points. Your own weight trend "
    "and training performance are the final judge, so adjust from the weekly check-in."
)

st.markdown("#### Cutting to your goal body fat")
st.markdown(
    """
- **Rate of loss: 0.5–1% of bodyweight per week**, slower the leaner you get. Helms et al. recommend this range to
  maximise muscle retention and note that leaner competitors are at greater risk of losing lean mass.
  PlusOne scales the cap from 1.0%/week at ≥20% body fat down to 0.5%/week at ≤12%.
- **Protein: 2.3–3.1 g per kg of lean mass**, higher when you're leaner and the deficit is bigger (Helms 2014). PlusOne
  also enforces a floor of 2.0 g per kg of bodyweight, in line with a 2025 meta-regression of resistance-trained people who
  kept lifting during a deficit (≈2.0 g/kg bodyweight or 2.5 g/kg fat-free mass to preserve lean mass).
- **Fat: ~25% of calories** (the researched range is 15–30%), never below 0.6 g/kg. **Carbs fill the rest**: very low-carb
  approaches are not recommended for lifters in the evidence reviewed.
- **Deficit cap:** never more than 25% of TDEE, and never below your BMR, so training quality holds up.
"""
)

st.markdown("#### Lean bulking")
st.markdown(
    """
- **Small surplus, slow gain.** Reviews for natural lifters suggest a modest surplus (roughly 5–15% over maintenance;
  Slater et al. cite ~360–480 kcal/day) and a gain of about **0.25–0.5% of bodyweight per week**. Faster gain mainly adds fat.
  PlusOne's paces are 5% (gentle), 10% (standard) and 15% (fast).
- **Protein ~2.0 g/kg bodyweight.** Morton's 2018 meta-analysis put the breakpoint near 1.6 g/kg (confidence interval up to
  2.2); later analyses argue ~2.0 g/kg on average and up to ~2.35 g/kg to be safe.
- **Carbs 4–7 g/kg** is the typical range for strength training; PlusOne warns if the plan drops far below it.
- **When to stop:** the 18% default bulk ceiling is a practical rule of thumb, not a study result. Change it in Plan → Advanced.
"""
)

st.markdown("#### TDEE")
st.markdown(
    """
- **BMR:** with a body-fat measurement PlusOne uses **Cunningham** (500 + 22 × lean kg), which had the smallest error in
  studies of athletes; Katch–McArdle is the close alternative. Without one it falls back to **Mifflin–St Jeor**, which tends
  to underestimate for muscular people.
- **Activity:** BMR × a daily-activity factor (1.25–1.60) plus the calories of your planned lifting and cardio.
- **Observed TDEE:** once you log calories for 10+ days, PlusOne works backwards from your actual weight trend
  (calories eaten − weight change × 7,700 kcal/kg). That is usually more accurate than any equation, though
  7,700 kcal/kg is an approximation and water shifts add noise.
"""
)

st.markdown("#### Skinfold body fat")
st.markdown(
    """
- **Jackson–Pollock 7- and 3-site** (1978 men, 1980 women) and **Durnin–Womersley 4-site** (1974) estimate body density
  from the sum of skinfolds; **Siri's equation** converts density to body-fat %.
- Typical error is **±3–4%** against lab methods, and a validation against a four-compartment model found the
  Jackson–Pollock equations underestimated body fat in women. Use the same sites, same side, same caliper and
  similar conditions each time and follow the **trend**.
"""
)

st.markdown("#### Progressive overload in PlusOne")
st.markdown(
    """
- **Double progression:** stay at one weight and add reps inside your rep range; when every planned set reaches the top
  of the range, PlusOne suggests adding your exercise's smallest weight jump and dropping back to the bottom of the range.
- **Estimated 1RM** uses the Epley formula, weight × (1 + reps / 30). It's less reliable above ~10 reps, so use it to compare
  your own sessions rather than as a test result.
- **Weekly hard sets per muscle:** ~10+ per week is a commonly cited guideline for growth.
"""
)

st.markdown("#### Sources")
st.markdown(
    """
- Helms ER, Aragon AA, Fitschen PJ. *Evidence-based recommendations for natural bodybuilding contest preparation: nutrition and supplementation.* J Int Soc Sports Nutr 2014. [Full text](https://pmc.ncbi.nlm.nih.gov/articles/PMC4033492)
- Effect of dietary protein on fat-free mass in energy-restricted, resistance-trained individuals (updated systematic review with meta-regression). [NSCA Strength & Conditioning Journal](https://journals.lww.com/nsca-scj/fulltext/9900/effect_of_dietary_protein_on_fat_free_mass_in.179.aspx)
- Nuckols G. *Protein science updated.* [Stronger By Science](https://www.strongerbyscience.com/protein-science/)
- Slater GJ et al. *Is an energy surplus required to maximize skeletal muscle hypertrophy associated with resistance training?* Front Nutr 2019. [Full text](https://pmc.ncbi.nlm.nih.gov/articles/PMC6710320)
- Iraki J, Fitschen P, Espinar S, Helms E. *Nutrition recommendations for bodybuilders in the off-season.* Sports 2019, and a [2023 follow-up on rate of gain](https://link.springer.com/article/10.1186/s40798-023-00651-y)
- Accuracy of resting metabolic rate prediction equations in athletes. [PubMed](https://pubmed.ncbi.nlm.nih.gov/28682934/) · Systematic review and meta-analysis of RMR equations, [Sports Medicine 2023](https://link.springer.com/article/10.1007/s40279-023-01896-z)
- Jackson AS, Pollock ML. *Generalized equations for predicting body density of men.* Br J Nutr 1978. [PubMed](https://pubmed.ncbi.nlm.nih.gov/14748950/) · Jackson, Pollock & Ward 1980 (women) · Durnin & Womersley 1974 · Siri 1961
- Skinfold equations validated against a four-compartment model. [PubMed](https://pubmed.ncbi.nlm.nih.gov/12716670/)
"""
)
st.caption("PlusOne is a training and nutrition tracker, not medical advice. If you have a medical condition, an eating disorder history, or you're under 18 or pregnant, talk to a clinician before cutting.")
