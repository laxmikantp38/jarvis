import { Skeleton } from "../../components/Skeleton";

/** The Command Center while its first answer is on the way: the same grid and sizes, as shimmering blocks. */
export function CommandSkeleton() {
  const tiles = (n: number, gap: string) => (
    <div className={`grid grid-cols-5 ${gap}`}>
      {Array.from({ length: n }, (_, i) => <Skeleton key={i} className="h-[95px] !rounded-[14px]" />)}
    </div>
  );
  return (
    <div role="status" aria-busy="true" aria-label="Loading the Command Center" className="space-y-[17px]">
      <div className="grid items-start pb-[7px] xl:grid-cols-[458fr_385fr_522fr]">
        <div className="min-w-0 space-y-[23px]">
          {tiles(5, "gap-[9px]")}
          <Skeleton className="ml-[23px] mr-[49px] h-[227px] !rounded-[14px]" />
        </div>
        <div />
        <div className="min-w-0 space-y-[23px]">
          {tiles(5, "gap-[11px]")}
          <Skeleton className="ml-[51px] mr-[55px] h-[227px] !rounded-[14px]" />
        </div>
      </div>
      <div className="grid gap-[14px] xl:grid-cols-[510fr_495fr_332fr]">
        {[0, 1, 2].map((i) => <Skeleton key={i} className="h-[199px] !rounded-[14px]" />)}
      </div>
      <div className="grid gap-[15px] xl:grid-cols-[440fr_458fr_437fr]">
        {[0, 1, 2].map((i) => <Skeleton key={i} className="h-[178px] !rounded-[14px]" />)}
      </div>
    </div>
  );
}
