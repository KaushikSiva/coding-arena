import { FormEvent, useEffect, useMemo, useRef, useState } from "react";

const API_BASE = import.meta.env.VITE_API_BASE ?? "http://127.0.0.1:8002";

type Provider = {
  configured: boolean;
  model: string;
  api_kind: string;
  mode: "live" | "missing" | string;
  timeout_seconds?: number;
};

type AppConfig = {
  default_question_count: number;
  providers: {
    openai: Provider;
    glm: Provider;
    gemini: Provider;
  };
};

type Question = {
  id: string;
  title: string;
  difficulty: string;
  topics: string[];
  prompt: string;
  signature: string;
  examples: Array<{ input: string; output: string }>;
  source?: string;
};

type Solution = {
  agent: string;
  language: string;
  approach: string;
  code: string;
  time_complexity: string;
  space_complexity: string;
  edge_cases: string[];
};

type Judgment = {
  winner: "glm" | "gemini" | "tie" | "no_winner" | string;
  summary: string;
  scores: { glm: number; gemini: number };
  glm_feedback: string;
  gemini_feedback: string;
  test_cases: Array<{
    case: string;
    expected: string;
    glm_assessment: string;
    gemini_assessment: string;
  }>;
  rationale: string[];
};

type Challenge = {
  index: number;
  question: Question;
  status: "queued" | "glm" | "gemini" | "judging" | "done";
  glm_solution?: Solution;
  gemini_solution?: Solution;
  judgment?: Judgment;
};

type MatchSummary = {
  winner: string;
  round_count: number;
  scoreline: {
    glm: number;
    gemini: number;
    tie: number;
    no_winner: number;
  };
  average_scores: {
    glm: number;
    gemini: number;
  };
  summary: string;
};

type LoopEvent = {
  type: string;
  at?: string;
  index?: number;
  agent?: "glm" | "gemini" | "openai";
  label?: string;
  question?: Question;
  questions?: Question[];
  solution?: Solution;
  judgment?: Judgment;
  results?: Challenge[];
  match_summary?: MatchSummary;
  summary?: string;
  message?: string;
  model?: string;
  api_kind?: string;
  mode?: string;
  operation?: string;
  timeout_seconds?: number;
  question_source?: string;
  providers?: {
    openai: Provider & { live: boolean };
    glm: Provider & { live: boolean };
    gemini: Provider & { live: boolean };
  };
};

type ActivityItem = {
  id: string;
  text: string;
  meta: string;
  kind: string;
};

const defaultInstructions =
  "Prefer a clean function-only answer. Include enough helper code for the solution to be runnable in an interview setting.";

function providerLabel(provider?: Provider) {
  if (!provider) {
    return "checking";
  }
  const prefix = provider.mode.toUpperCase();
  return `${prefix} / ${provider.model}`;
}

function App() {
  const [config, setConfig] = useState<AppConfig | null>(null);
  const [questionCount, setQuestionCount] = useState(5);
  const [language, setLanguage] = useState("python");
  const [difficulty, setDifficulty] = useState("mixed");
  const [instructions, setInstructions] = useState(defaultInstructions);
  const [running, setRunning] = useState(false);
  const [finished, setFinished] = useState(false);
  const [activeLabel, setActiveLabel] = useState("Ready for a 5-round match");
  const [challenges, setChallenges] = useState<Challenge[]>([]);
  const [activeRound, setActiveRound] = useState(1);
  const [matchSummary, setMatchSummary] = useState<MatchSummary | null>(null);
  const [activity, setActivity] = useState<ActivityItem[]>([]);
  const [questionSource, setQuestionSource] = useState<string>("judge decides");
  const [error, setError] = useState<string | null>(null);
  const abortRef = useRef<AbortController | null>(null);
  const autoFollowRoundRef = useRef(true);

  useEffect(() => {
    fetch(`${API_BASE}/api/config`)
      .then((response) => response.json())
      .then((nextConfig: AppConfig) => {
        setConfig(nextConfig);
        setQuestionCount(nextConfig.default_question_count || 5);
      })
      .catch(() => {
        setActivity([
          {
            id: crypto.randomUUID(),
            text: "Backend config unavailable. Start FastAPI before running live agents.",
            meta: "setup",
            kind: "error",
          },
        ]);
      });
  }, []);

  const stats = useMemo(() => {
    return challenges.reduce(
      (acc, challenge) => {
        if (challenge.status === "done") {
          acc.completed += 1;
        }
        const winner = challenge.judgment?.winner;
        if (winner === "glm") {
          acc.glm += 1;
        }
        if (winner === "gemini") {
          acc.gemini += 1;
        }
        if (winner === "tie") {
          acc.tie += 1;
        }
        acc.openaiScore += challenge.judgment
          ? Math.round((challenge.judgment.scores.glm + challenge.judgment.scores.gemini) / 2)
          : 0;
        acc.judged += challenge.judgment ? 1 : 0;
        return acc;
      },
      { completed: 0, glm: 0, gemini: 0, tie: 0, judged: 0, openaiScore: 0 },
    );
  }, [challenges]);

  const averageScore = stats.judged ? Math.round(stats.openaiScore / stats.judged) : 0;
  const totalQuestions = challenges.length || questionCount;

  const providerLine = useMemo(() => {
    const openai = config?.providers.openai;
    const glm = config?.providers.glm;
    const gemini = config?.providers.gemini;
    return {
      openai: providerLabel(openai),
      glm: providerLabel(glm),
      gemini: providerLabel(gemini),
    };
  }, [config]);

  async function runBattle(event: FormEvent) {
    event.preventDefault();
    if (running) {
      return;
    }

    const controller = new AbortController();
    abortRef.current = controller;
    setError(null);
    setFinished(false);
    setChallenges([]);
    autoFollowRoundRef.current = true;
    setActiveRound(1);
    setMatchSummary(null);
    setQuestionSource("judge decides");
    setActivity([]);
    setActiveLabel("Selecting random questions");
    setRunning(true);

    try {
      const response = await fetch(`${API_BASE}/api/run`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          question_count: questionCount,
          language,
          difficulty,
          instructions,
        }),
        signal: controller.signal,
      });

      if (!response.ok || !response.body) {
        throw new Error(`Backend returned ${response.status}`);
      }

      const reader = response.body.getReader();
      const decoder = new TextDecoder();
      let buffer = "";

      while (true) {
        const { value, done } = await reader.read();
        if (done) {
          break;
        }
        buffer += decoder.decode(value, { stream: true });
        const lines = buffer.split("\n");
        buffer = lines.pop() ?? "";
        for (const line of lines) {
          if (line.trim()) {
            applyLoopEvent(JSON.parse(line) as LoopEvent);
          }
        }
      }

      if (buffer.trim()) {
        applyLoopEvent(JSON.parse(buffer) as LoopEvent);
      }
    } catch (err) {
      if ((err as Error).name !== "AbortError") {
        setError((err as Error).message);
        setActiveLabel("Match stopped");
      }
    } finally {
      setRunning(false);
      abortRef.current = null;
    }
  }

  function applyLoopEvent(event: LoopEvent) {
    setActivity((current) => [toActivity(event), ...current].slice(0, 60));

    if (event.type === "run_started") {
      if (event.question_source) {
        setQuestionSource(event.question_source);
      }
      setActiveLabel(
        `GLM and Gemini are coding. OpenAI judge is ${event.providers?.openai.mode ?? "unavailable"}.`,
      );
      return;
    }

    if (event.type === "agent_started") {
      setActiveLabel(event.label ?? "Agent working");
      if (!event.index) {
        return;
      }
      syncActiveRound(event.index);
      updateChallenge(event.index, {
        status: event.agent === "glm" ? "glm" : event.agent === "gemini" ? "gemini" : "judging",
      });
      return;
    }

    if (event.type === "questions_selected" && event.questions) {
      setChallenges(
        event.questions.map((question, index) => ({
          index: index + 1,
          question,
          status: "queued",
        })),
      );
      autoFollowRoundRef.current = true;
      setActiveRound(1);
      setActiveLabel(`${event.questions.length} random questions selected`);
      return;
    }

    if (event.type === "glm_solution" && event.index && event.solution) {
      syncActiveRound(event.index);
      updateChallenge(event.index, { glm_solution: event.solution, status: "gemini" });
      return;
    }

    if (event.type === "gemini_solution" && event.index && event.solution) {
      syncActiveRound(event.index);
      updateChallenge(event.index, { gemini_solution: event.solution, status: "judging" });
      return;
    }

    if (event.type === "openai_judgment" && event.index && event.judgment) {
      syncActiveRound(event.index);
      updateChallenge(event.index, { judgment: event.judgment, status: "done" });
      return;
    }

    if (event.type === "match_summary" && event.match_summary) {
      setMatchSummary(event.match_summary);
      setActiveLabel(event.match_summary.summary);
      return;
    }

    if (event.type === "run_finished") {
      setFinished(true);
      if (event.match_summary) {
        setMatchSummary(event.match_summary);
      }
      setActiveLabel(event.summary ?? "Match complete");
      return;
    }

    if (event.type === "error") {
      setError(event.message ?? "Unknown backend error");
      setActiveLabel("Match stopped");
    }
  }

  function updateChallenge(index: number, patch: Partial<Challenge>) {
    setChallenges((current) =>
      current.map((challenge) => (challenge.index === index ? { ...challenge, ...patch } : challenge)),
    );
  }

  function syncActiveRound(index: number) {
    if (autoFollowRoundRef.current) {
      setActiveRound(index);
    }
  }

  function selectRound(index: number) {
    autoFollowRoundRef.current = false;
    setActiveRound(index);
  }

  function stopBattle() {
    abortRef.current?.abort();
    setRunning(false);
    setActiveLabel("Stopped by user");
  }

  return (
    <div className="app-shell">
      <header className="hero arena-hero">
        <nav className="topline" aria-label="Arena status">
          <span className="brand-mark">A/J</span>
          <span>Algorithm Judge</span>
          <span className="topline__status">Live agents</span>
        </nav>

        <div className="hero__copy">
          <p className="eyebrow">OpenAI-judged coding match</p>
          <h1>GLM vs Gemini. One match. OpenAI decides.</h1>
          <p>
            In each run, OpenAI generates five random original coding prompts, GLM and Gemini write
            independent code, and OpenAI judges each round with scores, edge-case notes, winners, and
            a final match summary.
          </p>
        </div>
        <div className="trace" aria-hidden="true">
          <span>GLM</span>
          <i />
          <span>Gemini</span>
          <i />
          <span>OpenAI</span>
        </div>
      </header>

      <main className="workspace arena-workspace">
        <section className="control-rail" aria-label="Match controls">
          <form onSubmit={runBattle}>
            <div className="section-label">Match setup</div>

            <label>
              <span>Rounds</span>
              <input
                type="range"
                min="1"
                max="10"
                value={questionCount}
                onChange={(event) => setQuestionCount(Number(event.target.value))}
              />
              <strong>{questionCount}</strong>
            </label>

            <label>
              <span>Difficulty</span>
              <select value={difficulty} onChange={(event) => setDifficulty(event.target.value)}>
                <option value="mixed">Mixed</option>
                <option value="easy">Easy</option>
                <option value="medium">Medium</option>
                <option value="hard">Hard</option>
              </select>
            </label>

            <label>
              <span>Language</span>
              <input value={language} onChange={(event) => setLanguage(event.target.value)} />
            </label>

            <label>
              <span>OpenAI judge/question instructions</span>
              <textarea
                value={instructions}
                onChange={(event) => setInstructions(event.target.value)}
                rows={6}
              />
            </label>

            <div className="button-row">
              <button className="primary" type="submit" disabled={running}>
                {running ? "Match running" : `Run ${questionCount}-round match`}
              </button>
              <button className="ghost" type="button" onClick={stopBattle} disabled={!running}>
                Stop
              </button>
            </div>
          </form>

          <div className="provider-strip">
            <p>GLM coder</p>
            <strong>{providerLine.glm}</strong>
            <p>Gemini coder</p>
            <strong>{providerLine.gemini}</strong>
            <p>OpenAI judge</p>
            <strong>{providerLine.openai}</strong>
          </div>
        </section>

        <section className="loop-stage arena-stage" aria-label="Coding match">
          <div className="stage-header">
            <div>
              <span className="section-label">Live arena</span>
              <h2>{activeLabel}</h2>
              <p className="source-line">Question source: {formatSource(questionSource)}</p>
            </div>
            <div className="metrics" aria-label="Arena metrics">
              <span>{stats.completed}/{totalQuestions} judged</span>
              <span>{stats.glm} GLM wins</span>
              <span>{stats.gemini} Gemini wins</span>
              <span>{stats.tie} ties</span>
              <span>{averageScore ? `${averageScore} avg score` : "awaiting judge"}</span>
            </div>
          </div>

          {error && <div className="error-line">{error}</div>}

          <div className="challenge-list">
            {challenges.length === 0 ? (
              <div className="empty-arena">
                <p>Run the match to let OpenAI generate random prompts.</p>
                <strong>Default flow: 5 rounds, OpenAI questions, GLM solution, Gemini solution, OpenAI judgment.</strong>
              </div>
            ) : (
              <RoundTabs
                activeRound={activeRound}
                challenges={challenges}
                onSelectRound={selectRound}
              />
            )}
          </div>
        </section>

        <aside className="artifact-pane scoreboard" aria-label="Scoreboard">
          <div className="artifact-header">
            <div>
              <span className="section-label">Scoreboard</span>
              <h2>{finished ? "Match summary" : "Live match"}</h2>
            </div>
          </div>

          <MatchSummaryCard summary={matchSummary} />

          <div className="score-stack">
            <ScoreLine label="GLM wins" value={stats.glm} />
            <ScoreLine label="Gemini wins" value={stats.gemini} />
            <ScoreLine label="Ties" value={stats.tie} />
            <ScoreLine label="Average judged score" value={averageScore || "-"} />
          </div>

          <div className="activity">
            <span className="section-label">Event feed</span>
            {activity.map((item) => (
              <div className={`activity-item is-${item.kind}`} key={item.id}>
                <p>{item.text}</p>
                <small>{item.meta}</small>
              </div>
            ))}
          </div>
        </aside>
      </main>
    </div>
  );
}

function RoundTabs({
  activeRound,
  challenges,
  onSelectRound,
}: {
  activeRound: number;
  challenges: Challenge[];
  onSelectRound: (round: number) => void;
}) {
  const activeChallenge = challenges.find((challenge) => challenge.index === activeRound) ?? challenges[0];
  return (
    <div className="round-tabs-shell">
      <div className="round-tabs" role="tablist" aria-label="Match rounds">
        {challenges.map((challenge) => (
          <button
            aria-selected={challenge.index === activeChallenge.index}
            className={`round-tab is-${challenge.status}`}
            key={challenge.question.id}
            onClick={() => onSelectRound(challenge.index)}
            role="tab"
            type="button"
          >
            <span>Round {challenge.index}</span>
            <strong>{challenge.judgment ? formatWinner(challenge.judgment.winner) : challenge.status}</strong>
          </button>
        ))}
      </div>
      <ChallengeCard challenge={activeChallenge} />
    </div>
  );
}

function ChallengeCard({ challenge }: { challenge: Challenge }) {
  return (
    <article className={`challenge-card is-${challenge.status}`}>
      <div className="challenge-question">
        <span>R{challenge.index}</span>
        <div>
          <div className="round-title">
            <h3>{challenge.question.title}</h3>
            <span>{challenge.status}</span>
          </div>
          {challenge.judgment && (
            <div className={`winner-strip winner-${challenge.judgment.winner}`}>
              <strong>Round winner: {formatWinner(challenge.judgment.winner)}</strong>
              <span>
                GLM {challenge.judgment.scores.glm} / Gemini {challenge.judgment.scores.gemini}
              </span>
            </div>
          )}
          <p>{challenge.question.prompt}</p>
          {challenge.question.source && <em className="source-chip">{formatSource(challenge.question.source)}</em>}
          <code>{challenge.question.signature}</code>
          <div className="topic-row">
            <b>{challenge.question.difficulty}</b>
            {challenge.question.topics.map((topic) => (
              <small key={topic}>{topic}</small>
            ))}
          </div>
        </div>
      </div>

      <div className="solution-grid">
        <SolutionPane label="GLM" solution={challenge.glm_solution} />
        <SolutionPane label="Gemini" solution={challenge.gemini_solution} />
      </div>

      {challenge.judgment && <JudgmentPanel judgment={challenge.judgment} />}
    </article>
  );
}

function SolutionPane({ label, solution }: { label: string; solution?: Solution }) {
  return (
    <div className="solution-pane">
      <div className="solution-head">
        <strong>{label}</strong>
        <span>{solution ? `${solution.time_complexity} / ${solution.space_complexity}` : "waiting"}</span>
      </div>
      {solution ? (
        <>
          <p>{solution.approach}</p>
          <pre>{solution.code}</pre>
        </>
      ) : (
        <p className="muted">Solution will stream here.</p>
      )}
    </div>
  );
}

function JudgmentPanel({ judgment }: { judgment: Judgment }) {
  return (
    <div className={`judge-block winner-${judgment.winner}`}>
      <div className="judge-score">
        <span>Winner</span>
        <strong>{judgment.winner.replace(/_/g, " ")}</strong>
      </div>
      <div>
        <p>{judgment.summary}</p>
        <div className="judge-scores">
          <span>GLM {judgment.scores.glm}</span>
          <span>Gemini {judgment.scores.gemini}</span>
        </div>
        <small>{judgment.glm_feedback}</small>
        <small>{judgment.gemini_feedback}</small>
        {judgment.rationale.length > 0 && (
          <div className="why-list">
            <strong>Why OpenAI chose {formatWinner(judgment.winner)}</strong>
            {judgment.rationale.map((reason) => (
              <small key={reason}>{reason}</small>
            ))}
          </div>
        )}
        {judgment.test_cases.slice(0, 2).map((testCase) => (
          <small key={`${testCase.case}-${testCase.expected}`}>
            Case {testCase.case} {"->"} {testCase.expected}: GLM {testCase.glm_assessment}; Gemini{" "}
            {testCase.gemini_assessment}
          </small>
        ))}
      </div>
    </div>
  );
}

function ScoreLine({ label, value }: { label: string; value: number | string }) {
  return (
    <div className="score-line">
      <span>{label}</span>
      <strong>{value}</strong>
    </div>
  );
}

function MatchSummaryCard({ summary }: { summary: MatchSummary | null }) {
  if (!summary) {
    return (
      <div className="match-card is-pending">
        <span>Match</span>
        <strong>Awaiting final judgment</strong>
        <p>OpenAI will summarize the match after all rounds are judged.</p>
      </div>
    );
  }

  return (
    <div className={`match-card winner-${summary.winner}`}>
      <span>Match winner</span>
      <strong>{formatWinner(summary.winner)}</strong>
      <p>{summary.summary}</p>
      <div className="match-scoreline">
        <small>GLM {summary.scoreline.glm}</small>
        <small>Gemini {summary.scoreline.gemini}</small>
        <small>Ties {summary.scoreline.tie}</small>
      </div>
      <div className="match-scoreline">
        <small>Avg GLM {summary.average_scores.glm}</small>
        <small>Avg Gemini {summary.average_scores.gemini}</small>
      </div>
    </div>
  );
}

function formatWinner(winner: string) {
  if (winner === "glm") {
    return "GLM";
  }
  if (winner === "gemini") {
    return "Gemini";
  }
  if (winner === "tie") {
    return "Tie";
  }
  return winner.replace(/_/g, " ");
}

function formatSource(source: string) {
  if (source === "openai_generated") {
    return "OpenAI generated";
  }
  return source.replace(/_/g, " ");
}

function toActivity(event: LoopEvent): ActivityItem {
  const timestamp = event.at ? new Date(event.at).toLocaleTimeString() : "event";
  const apiMeta =
    event.type === "api_call_started" ||
    event.type === "api_call_finished" ||
    event.type === "api_call_failed"
      ? [event.mode?.toUpperCase(), event.model, event.index ? `round ${event.index}` : event.operation]
          .concat(event.timeout_seconds ? [`${event.timeout_seconds}s cap`] : [])
          .filter(Boolean)
          .join(" / ")
      : "";
  const meta = apiMeta || (event.index ? `round ${event.index}` : timestamp);
  const text =
    event.label ??
    event.summary ??
    event.message ??
    (event.type === "questions_selected"
      ? "Random questions selected"
      : event.type === "glm_solution"
        ? "GLM submitted code"
        : event.type === "gemini_solution"
          ? "Gemini submitted code"
          : event.type === "openai_judgment"
            ? "OpenAI judgment received"
            : event.type === "match_summary"
              ? "Match summary received"
              : event.type === "api_call_started"
                ? "Live API call started"
                : event.type === "api_call_finished"
                  ? "Live API call finished"
                  : event.type === "api_call_failed"
                    ? "Live API call failed"
                    : event.type.replace(/_/g, " "));
  return {
    id: crypto.randomUUID(),
    text,
    meta,
    kind: event.type,
  };
}

export default App;
