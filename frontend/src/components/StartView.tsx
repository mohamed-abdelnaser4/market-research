import { useState, type FormEvent } from "react";
import type { ApiConfig, ResearchRequest } from "../types";
import HeaderBar from "./HeaderBar";

interface Props {
  config: ApiConfig;
  onSubmit: (request: ResearchRequest) => void;
  error: string;
}

export default function StartView({ config, onSubmit, error }: Props) {
  const [idea, setIdea] = useState("");
  const [targetCustomer, setTargetCustomer] = useState("");
  const [geography, setGeography] = useState("");

  function handleSubmit(event: FormEvent) {
    event.preventDefault();
    if (!idea.trim() || !config.available) {
      return;
    }
    onSubmit({
      idea: idea.trim(),
      target_customer: targetCustomer.trim(),
      geography: geography.trim(),
    });
  }

  return (
    <>
      <HeaderBar />
      <div className="block-tight">
        <h1 className="start-heading">Is your idea worth building?</h1>
        <p className="start-lead">
          Describe a startup or product idea. The agent researches the market and returns a
          cited brief you can save as a PDF.
        </p>
      </div>
      <form className="form-stack" onSubmit={handleSubmit}>
        <div className="field">
          <label htmlFor="idea">Your idea</label>
          <textarea
            id="idea"
            rows={4}
            required
            maxLength={config.max_idea_chars}
            value={idea}
            onChange={(event) => setIdea(event.target.value)}
          />
        </div>
        <div className="field-row">
          <div className="field">
            <label htmlFor="customer">
              Target customer <span className="optional">(optional)</span>
            </label>
            <input
              id="customer"
              type="text"
              value={targetCustomer}
              onChange={(event) => setTargetCustomer(event.target.value)}
            />
          </div>
          <div className="field">
            <label htmlFor="geography">
              Geography <span className="optional">(optional)</span>
            </label>
            <input
              id="geography"
              type="text"
              value={geography}
              onChange={(event) => setGeography(event.target.value)}
            />
          </div>
        </div>
        <div className="action-row">
          <button type="submit" className="primary" disabled={!config.available}>
            Research this idea
          </button>
          <span className="helper">
            Takes a few minutes. Limit: {config.limits.per_ip_per_hour} briefs per hour.
          </span>
        </div>
        {!config.available && (
          <p className="error-line" role="alert">
            Runs are temporarily disabled.
          </p>
        )}
        {error && (
          <p className="error-line" role="alert">
            {error}
          </p>
        )}
      </form>
      <div className="what-you-get">
        <span className="eyebrow">What you get</span>
        <span className="what-item">Claims with numbered citations and the quoted excerpt</span>
        <span className="what-item">Sources that disagree, flagged instead of smoothed over</span>
        <span className="what-item">A source list with retrieval dates</span>
      </div>
    </>
  );
}
