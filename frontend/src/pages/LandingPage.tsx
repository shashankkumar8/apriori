import React, { useState } from "react";
import { ForecastChart, useLab } from "../components/LabCharts";

const EXAMPLES = [
  ["Sunscreen", "We are launching a sunscreen for college students and we have ₹10 lakh."],
  ["Earbuds", "New earbuds for coding students, ₹6 lakh. No skit creators."],
  ["Protein bar", "Protein bar launch for gym beginners, 3 lakh, avoid shorts."],
];
export const LandingPage: React.FC<{ onNavigate: (path: string) => void }> = ({ onNavigate }) => {
  const [brief, setBrief] = useState("");
  const [odd, setOdd] = useState(false);
  const [reveal, setReveal] = useState(false);
  const { lab } = useLab();
  const heroExample = lab?.examples?.[0]?.posts?.slice(0, 8) || [];
  const heroHits = heroExample.filter((p) => p.actual >= p.low && p.actual <= p.high).length;
  const calEntries = lab ? Object.entries(lab.calibration) : [];
  const cqrEntry =
    lab?.calibration["Format-stratified Split CQR"] ||
    lab?.calibration["Raw quantile model"] ||
    (calEntries[0] ? calEntries[0][1] : null);

  const start = (e?: React.FormEvent) => {
    e?.preventDefault();
    sessionStorage.setItem("apriori.brief", brief.trim().length >= 3 ? brief.trim() : EXAMPLES[0][1]);
    onNavigate("/plan");
  };

  const split = odd
    ? [["Creator A", 42, "3 posts"], ["Creator B", 12, "1 trial post"], ["Creator C", 28, "2 posts"], ["Creator D", 18, "1 post"]]
    : [["Creator A", 42, "3 posts"], ["Creator B", 36, "3 posts"], ["Creator C", 18, "1 post"], ["Unspent", 4, "kept back"]];

  return (
    <div className="lp">
      <section className="lp-stage">
        <header className="lp-nav">
          <span className="lp-mark">Apriori</span>
          <nav>
            <button onClick={() => onNavigate("/lab")}>Evidence Lab</button>
            <button onClick={() => onNavigate("/trust")}>Trust Center</button>
            <button onClick={() => start()}>Open Planner</button>
          </nav>
        </header>

        <div className="lp-hero">
          <div>
            <div className="campaign-label">CREATOR CAMPAIGNS / YOUTUBE</div>
            <h1>Which creators should you hire?</h1>
            <p>Enter your product, audience and budget. See who to hire, how many posts to buy and what each post could deliver.</p>
            <form onSubmit={start}>
              <label htmlFor="lp-brief">Campaign brief ? Use a fictional example. Gemini may process this text.</label>
              <textarea id="lp-brief" rows={3} value={brief} placeholder={EXAMPLES[0][1]} maxLength={2000}
                onChange={(e) => setBrief(e.target.value)} />
              <div className="lp-actions">
                <button type="submit" className="lp-go">Build my plan</button>
                {EXAMPLES.map(([name, text]) => (
                  <button type="button" key={name} className="lp-chip" onClick={() => setBrief(text)}>{name}</button>
                ))}
              </div>
            </form>
          </div>

          <figure className="forecast-preview">
            <figcaption>Forecast vs. outcome</figcaption>
            {lab && heroExample.length ? <>
              <p>{lab.examples[0].creator} / {heroExample.length} later uploads / target 80% range</p>
              <ForecastChart posts={heroExample} reveal={reveal} />
              <button className="lp-go" onClick={() => setReveal(!reveal)} aria-pressed={reveal}>
                {reveal ? "Hide outcomes" : "Reveal real views"}
              </button>
              <p aria-live="polite">{reveal ? `${heroHits} of ${heroExample.length} fell inside the range.` : "How often did the forecast hold up?"}</p>
              <button className="lp-toggle" onClick={() => onNavigate("/lab")}>Explore the evidence</button>
            </> : <p>Forecast examples unavailable. You can still open the planner.</p>}
          </figure>
        </div>
      </section>
      <main>
        <section className="lp-split">
          <p>Historical replay using cumulative views at collection. Lab coverage {cqrEntry ? (100 * cqrEntry.coverage).toFixed(1) + "%" : "unavailable"} for the example model. Fees are simulated.</p>
          <h2>How a warning changes the plan</h2>
          <p>Creator B’s topic is rising. Now suppose B’s engagement looks unusual.</p>
          <button className="lp-toggle" aria-pressed={odd} onClick={() => setOdd(!odd)}>
            {odd ? "B’s numbers look unusual" : "B’s numbers look normal"}
          </button>
          <div className="lp-bar">
            {split.map(([name, pct, note], i) => (
              <div key={name} className={`seg s${i}`} style={{ flexGrow: Number(pct) }}>
                <strong>{name}</strong><span>{note}</span>
              </div>
            ))}
          </div>
          <p>{odd
            ? "B drops to a single trial post, D takes the freed money, and you are told what to check."
            : "Nothing conflicts, so B gets a full package."}</p>
        </section>

        <section className="lp-steps">
          <h2>Three checks that are allowed to disagree</h2>
          <ol>
            <li><h3>Is the topic still rising?</h3><p>A forecast over recent weekly views, so you do not buy into a trend that is ending.</p></li>
            <li><h3>How will their next post do?</h3><p>A model trained on past posts gives a low, middle and high figure, wider when history is thin.</p></li>
            <li><h3>Do the numbers look right?</h3><p>Unusual engagement or heavy sponsorship is flagged for you to check. Review the evidence before committing.</p></li>
          </ol>
        </section>

        <section className="lp-limits">
          <h2>What we will not pretend to know</h2>
          <p>Creator fees are simulated until you enter real quotes. A sudden viral spike cannot be predicted.</p>
          <button className="lp-go" onClick={() => start()}>Build my plan</button>
        </section>
      </main>
    </div>
  );
};
