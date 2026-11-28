import { DiffEditor } from "@monaco-editor/react";
import { useMediaQuery } from "../../hooks/useMediaQuery";
import { monacoLanguage } from "../../utils/format";
import { Loading } from "../common/States";
import { editorOptions } from "./monaco";

export default function DiffView({ path, language, original, modified }: { path: string; language: string; original: string; modified: string }) {
  const wide = useMediaQuery("(min-width: 900px)");
  return (
    <DiffEditor original={original} modified={modified} language={monacoLanguage(path, language)} theme="clarity" loading={<Loading label="Loading comparison" />}
      keepCurrentOriginalModel keepCurrentModifiedModel options={{ ...editorOptions, renderSideBySide: wide, useInlineViewWhenSpaceIsLimited: true }} />
  );
}
