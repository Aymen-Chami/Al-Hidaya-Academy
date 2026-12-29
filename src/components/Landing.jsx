// What visitors see above the class list: a welcome banner, how to register, and the school's
// details (only the ones the Principal has filled in).
import { ArrowRight, Clock, LogIn, MapPin, Phone } from "lucide-react";
import { schoolInfoApi } from "../api/endpoints";
import { useResource } from "../lib/hooks";

const STEPS = [
  ["Create an account", "Use your email. We send a code to confirm it."],
  ["Add your children", "Include an emergency contact and any allergies."],
  ["Choose their classes", "One in each period. The Principal confirms, and you get an email."],
];

export default function Landing({ navigate, checking }) {
  const info = useResource(schoolInfoApi.get, { interval: 0 }).data;
  const details = [
    [Clock, "Class times", info?.class_times],
    [MapPin, "Where we are", info?.address],
    [Phone, "Contact", info?.contact],
  ].filter(([, , text]) => text);
  return (
    <>
      <section className="banner" aria-labelledby="banner-title">
        <div className="banner__copy">
          <p className="banner__eyebrow">Al Hidayah Academy</p>
          <h1 id="banner-title" className="banner__title">
            Sunday School
          </h1>
          <p className="banner__lede">Sign your children up, follow their progress and hear from their teachers, all in one place.</p>
          {!checking && (
            <div className="banner__actions">
              <button type="button" className="btn btn--gold btn--lg" onClick={() => navigate("signup")}>
                Create an account
                <ArrowRight className="btn__arrow" size={18} aria-hidden="true" />
              </button>
              <button type="button" className="btn btn--on-navy btn--lg" onClick={() => navigate("login")}>
                <LogIn size={17} aria-hidden="true" />
                Log in
              </button>
            </div>
          )}
        </div>
        <Ornament />
      </section>

      <section className="register" aria-labelledby="steps-title">
        <h2 id="steps-title" className="periods__title">
          How to register
        </h2>
        <ol>
          {STEPS.map(([title, text], i) => (
            <li key={title}>
              <span className="register__number" aria-hidden="true">
                {i + 1}
              </span>
              <div>
                <h3 className="register__title">{title}</h3>
                <p className="muted">{text}</p>
              </div>
            </li>
          ))}
        </ol>
      </section>

      {details.length > 0 && (
        <section className="details" aria-label="School details">
          {details.map(([Icon, title, text]) => (
            <div key={title} className="panel">
              <Icon className="details__icon" size={22} aria-hidden="true" />
              <h2 className="register__title">{title}</h2>
              <p className="prewrap">{text}</p>
            </div>
          ))}
        </section>
      )}
    </>
  );
}

// A large eight-pointed star (the same figure as the background pattern), drawn in gold lines.
function Ornament() {
  const star = "M80 40 68.28 51.72 68.28 68.28 51.72 68.28 40 80 28.28 68.28 11.72 68.28 11.72 51.72 0 40 11.72 28.28 11.72 11.72 28.28 11.72 40 0 51.72 11.72 68.28 11.72 68.28 28.28z";
  return (
    <svg className="banner__ornament" viewBox="-4 -4 88 88" fill="none" stroke="currentColor" aria-hidden="true">
      <circle cx="40" cy="40" r="41" strokeWidth="0.4" />
      {[1, 0.86, 0.6, 0.46, 0.22].map((scale, i) => (
        <path key={scale} d={star} strokeWidth={0.6 / scale} transform={`translate(40 40) rotate(${i % 2 ? 22.5 : 0}) scale(${scale}) translate(-40 -40)`} />
      ))}
    </svg>
  );
}
