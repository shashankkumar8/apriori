import React, { useState } from "react";

const EXAMPLES = [
  ["Sunscreen", "We are launching a sunscreen for college students and we have ₹10 lakh."],
  ["Earbuds", "New earbuds for coding students, ₹6 lakh. No skit creators."],
  ["Protein bar", "Protein bar launch for gym beginners, 3 lakh, avoid shorts."],
];
const CEILING = 140000;
const inr = (n: number) => `₹${n.toLocaleString("en-IN")}`;

export const LandingPage: React.FC<{ onNavigate: (path: string) => void }> = ({ onNavigate }) => {
  const [brief, setBrief] = useState("");
  const [fee, setFee] = useState(120000);
  const [odd, setOdd] = useState(false);
  const over = fee > CEILING;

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
            <button onClick={() => onNavigate("/trust")}>How we test it</button>
            <button onClick={() => start()}>Open the planner</button>
          </nav>
        </header>

        <div className="lp-hero">
          <div>
            <h1>Don’t pay a creator on a hunch.</h1>
            <p>Say what you are launching. See who to back, what to expect and the most you should pay, before any money moves.</p>
            <form onSubmit={start}>
              <label htmlFor="lp-brief">Your campaign, in a sentence or two</label>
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

          <figure className="lp-ticket">
            <figcaption>An agency has quoted you. Drag the fee. Figures are illustrative.</figcaption>
            <output>{inr(fee)}<small> per post</small></output>
            <input type="range" min={60000} max={220000} step={5000} value={fee}
              aria-label="Quoted fee per post" onChange={(e) => setFee(Number(e.target.value))} />
            <div key={String(over)} className={over ? "lp-stamp no" : "lp-stamp yes"} role="status">
              {over ? "Walk away" : "Take it"}
            </div>
            <p>{over ? `${inr(fee - CEILING)} above your ceiling of ${inr(CEILING)}.` : `${inr(CEILING - fee)} of room under your ceiling.`}</p>
            <dl>
              <div><dt>Likely views per post</dt><dd>41k to 96k</dd></div>
              <div><dt>Middle estimate</dt><dd>62k</dd></div>
            </dl>
          </figure>
        </div>
      </section>

      <main>
        <section className="lp-split">
          <h2>Watch the plan change its mind</h2>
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
            <li><h3>Do the numbers look right?</h3><p>Unusual engagement or heavy sponsorship is flagged for you to check. It is never called fake.</p></li>
          </ol>
        </section>

        <section className="lp-return">
          <div>
            <h2>Come back after the campaign</h2>
            <p>Enter the real views. See whether they landed inside the forecast, and build a record you can show your finance team.</p>
          </div>
          <div className="lp-score">
            <p>Example record</p>
            <strong>4 of 5</strong>
            <span>results inside the forecast range</span>
          </div>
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
