import { useQuery } from "@tanstack/react-query";
import type { ReactNode } from "react";
import { api, type SystemReport, unwrap } from "../api/client";
import { en } from "../i18n/en";
import { useWords } from "../network/system";
import { useProgram } from "./program";

const t = en.system;

export function SystemCheck() {
  const check = useQuery({
    queryKey: ["system"],
    queryFn: () => unwrap(api.GET("/api/system")),
    staleTime: Number.POSITIVE_INFINITY,
  });
  return (
    <section className="system-check" aria-busy={check.isFetching}>
      {check.isPending && <p>{t.running}</p>}
      {check.isError && (
        <>
          <p className="verdict bad">
            {t.unavailable} {check.error.message}
          </p>
          <button type="button" onClick={() => check.refetch()} disabled={check.isFetching}>
            {t.retry}
          </button>
        </>
      )}
      {check.data && <Report report={check.data} />}
      <p className="quiet credits">{t.credits}</p>
    </section>
  );
}

function Report({ report }: { report: SystemReport }) {
  const program = useProgram().data;
  const words = useWords();
  return (
    <>
      <p className={`verdict ${report.ok ? "good" : "bad"}`}>{report.ok ? t.passed : t.failed}</p>
      <dl className="facts">
        <Fact name={t.raster}>{report.raster_formats}</Fact>
        <Fact name={t.vector}>{report.vector_formats}</Fact>
        <Fact name={t.sample}>{works(report.sample_raster_ok)}</Fact>
        <Fact name={t.page}>{works(report.sample_page_ok)}</Fact>
        <Fact name={t.spatialIndex}>{works(report.sqlite_features.rtree)}</Fact>
        <Fact name={t.textSearch}>{works(report.sqlite_features.fts5)}</Fact>
        <Fact name={t.partialSearch}>{works(report.sqlite_features.trigram)}</Fact>
        {program && (
          <Fact name={t.protection}>{program.protected ? words.isProtected : t.ownCare}</Fact>
        )}
        {report.missing_drivers.length > 0 && (
          <Fact name={t.missing}>{report.missing_drivers.join(", ")}</Fact>
        )}
        <Fact name="GDAL">{report.gdal}</Fact>
        <Fact name="GEOS">{report.geos}</Fact>
        <Fact name="SQLite">{report.sqlite}</Fact>
        <Fact name="Python">{report.python}</Fact>
      </dl>
    </>
  );
}

function Fact({ name, children }: { name: string; children: ReactNode }) {
  return (
    <div>
      <dt>{name}</dt>
      <dd>{children}</dd>
    </div>
  );
}

const works = (ok: boolean | undefined) => (ok ? t.yes : t.no);
