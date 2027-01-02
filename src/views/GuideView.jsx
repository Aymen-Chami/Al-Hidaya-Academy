// How to do everything in the portal, step by step. The text lives on the server (guide.json), where the chat
// answers from it too. The Principal can read every role's guide, to help others.
import { useEffect, useState } from "react";
import { ArrowRight, BookOpenCheck } from "lucide-react";
import { guideApi } from "../api/endpoints";
import { ROLE_LABELS, useAuth } from "../auth/context";
import { EmptyState, ErrorState, LoadingState, PageHeader, SearchField, Segmented } from "../components/ui";
import { useResource } from "../lib/hooks";

const TABS = { family: "Parents", teacher: "Teachers", management: "Management", principal: "Principal" };
const plain = (text) => text.toLowerCase();

export default function GuideView({ navigate, params }) {
  const { user } = useAuth();
  const res = useResource(guideApi.get, { interval: 0 });
  const wanted = params.get("topic"); // the chat links straight to a topic
  // What was chosen or typed counts until the chat links to another topic.
  const [view, setView] = useState({ topic: wanted, role: null, query: "" });
  const { role: picked, query } = view.topic === wanted ? view : { role: null, query: "" };
  const setPicked = (r) => setView({ topic: wanted, role: r, query });
  const setQuery = (text) => setView({ topic: wanted, role: picked, query: text });
  const loaded = Boolean(res.data);
  useEffect(() => {
    if (loaded && wanted) document.getElementById(`topic-${wanted}`)?.scrollIntoView({ block: "center" });
  }, [loaded, wanted]);

  if (res.loading) return <LoadingState label="Loading the guide…" />;
  if (!res.data) return <ErrorState error={res.error} onRetry={res.reload} />;
  const guides = res.data.guides;
  const role = picked ?? guides.find((g) => g.topics.some((t) => t.id === wanted))?.role ?? user.role;
  const guide = guides.find((g) => g.role === role) ?? guides[0];
  const q = plain(query.trim());
  const topics = guide.topics.filter((t) => !q || q.split(/\s+/).every((w) => plain([t.title, t.words, ...t.steps].join(" ")).includes(w)));
  const sections = [...new Set(topics.map((t) => t.section))];
  // Another role's pages may not open for this person.
  const mine = guide.role === user.role || guide.role === "family";

  return (
    <div className="page">
      <PageHeader eyebrow="Help" icon={BookOpenCheck} title="How to use the portal" description="Short steps for everything you can do here. You can also ask with the round button at the bottom right." />
      {guides.length > 1 && (
        <div className="page-tabs">
          <Segmented label="Guide for" options={guides.map((g) => ({ value: g.role, label: TABS[g.role] }))} value={guide.role} onChange={setPicked} />
        </div>
      )}
      {!q && (
        <section className="panel" aria-labelledby="start-title">
          <h2 id="start-title" className="panel__title">
            {guide.role === user.role ? "Start here" : `Start here: ${ROLE_LABELS[guide.role].toLowerCase()}`}
          </h2>
          <ol className="guide-start">
            {guide.start.map((s) => (
              <li key={s.text}>
                {mine ? (
                  <button type="button" onClick={() => navigate(s.page)}>
                    {s.text}
                    <ArrowRight size={16} aria-hidden="true" />
                  </button>
                ) : (
                  <span>{s.text}</span>
                )}
              </li>
            ))}
          </ol>
        </section>
      )}
      <div className="guide-search">
        <SearchField id="guide-search" query={query} setQuery={setQuery} label="Find in the guide" placeholder="Payment, absence, password…" />
      </div>
      {sections.length === 0 && (
        <EmptyState icon={BookOpenCheck} title={`Nothing about “${query.trim()}”`}>
          Try another word, or ask with the round button at the bottom right.
        </EmptyState>
      )}
      {sections.map((section) => (
        <section key={section} className="panel section-gap" aria-label={section}>
          <h2 className="panel__title">{section}</h2>
          {topics
            .filter((t) => t.section === section)
            .map((t) => (
              <details key={t.id} id={`topic-${t.id}`} className="guide-topic" open={t.id === wanted || (q !== "" && topics.length <= 3)}>
                <summary>{t.title}</summary>
                <TopicSteps topic={t} />
                {mine && <OpenPage page={t.page} label={t.title} navigate={navigate} />}
              </details>
            ))}
        </section>
      ))}
    </div>
  );
}

const OpenPage = ({ page, label, navigate }) => (
  <button type="button" className="btn btn--ghost btn--sm" aria-label={`Open the page: ${label}`} onClick={() => navigate(page)}>
    Open the page
    <ArrowRight size={15} aria-hidden="true" />
  </button>
);

const TopicSteps = ({ topic }) => (
  <>
    <ol>
      {topic.steps.map((s) => (
        <li key={s}>{s}</li>
      ))}
    </ol>
    {topic.tip && <p className="muted">{topic.tip}</p>}
  </>
);
