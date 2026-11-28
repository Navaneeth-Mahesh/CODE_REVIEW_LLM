import { FindingList } from "./FindingList";

export default function Issues() {
  return (
    <div className="mx-auto max-w-4xl px-4 py-8 sm:px-8">
      <h2 className="display mb-5 text-[34px]">Issues and bugs</h2>
      <FindingList kind="quality" />
    </div>
  );
}
