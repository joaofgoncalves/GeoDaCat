import { FolderPlus, Globe, type LucideIcon, Sparkles } from "lucide-react";
import { useAddExample } from "../api/queries";
import { en } from "../i18n/en";
import { useAccess } from "../network/access";

const t = en.welcome;

interface Props {
  onAdd: () => void;
  onDatabase: () => void;
  onService: () => void;
  onGuide: () => void;
}

/** What one sees when the catalogue is empty: three ways to begin. */
export function Welcome({ onAdd, onDatabase, onService, onGuide }: Props) {
  const { is_host, may_change, computer } = useAccess();
  const example = useAddExample();
  if (!computer) return <main className="welcome" />; // not known yet who is asking
  return (
    <main className="welcome">
      <img src="/icon.svg" alt="" width={64} height={64} />
      <h2>{may_change ? t.title : t.guestTitle}</h2>
      <p>{may_change ? t.text : t.guestText}</p>
      {may_change && (
        <div className="ways">
          <Way icon={FolderPlus} {...t.ways.folder} onClick={onAdd} />
          {is_host && <Way icon={Globe} {...t.ways.service} onClick={onService} />}
          {is_host && (
            <Way
              icon={Sparkles}
              {...t.ways.example}
              text={example.isPending ? t.making : t.ways.example.text}
              disabled={example.isPending}
              onClick={() => example.mutate()}
            />
          )}
        </div>
      )}
      {example.error && (
        <p className="bad" role="alert">
          {example.error.message}
        </p>
      )}
      <p className="quiet">
        {is_host && (
          <button type="button" className="text-button" onClick={onDatabase}>
            {t.database}
          </button>
        )}
        <button type="button" className="text-button" onClick={onGuide}>
          {t.guide}
        </button>
      </p>
    </main>
  );
}

interface WayProps {
  icon: LucideIcon;
  name: string;
  text: string;
  disabled?: boolean;
  onClick: () => void;
}

function Way({ icon: Icon, name, text, disabled, onClick }: WayProps) {
  return (
    <button type="button" className="way" disabled={disabled} onClick={onClick}>
      <Icon size={26} strokeWidth={1.6} />
      <strong>{name}</strong>
      <span>{text}</span>
    </button>
  );
}
