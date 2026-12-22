import * as Menu from "@radix-ui/react-dropdown-menu";
import {
  Copy,
  Ellipsis,
  EyeOff,
  FolderOpen,
  Map as MapIcon,
  MapPin,
  MapPlus,
  Pencil,
  ScanSearch,
  SquaresIntersect,
  Table2,
} from "lucide-react";
import type { ReactNode } from "react";
import type { Details } from "../api/client";
import { useAddToMap, useMakeMap } from "../composer/queries";
import { ExportMenu } from "../export/ExportMenu";
import { hasTable, sceneName, shownName } from "../format";
import { en } from "../i18n/en";
import { useAccess, useOpenFolder } from "../network/access";
import { factsOf, isPictures } from "../online/facts";
import { ShowOnMap } from "../online/ServicesPanel";
import { useSetAside } from "../organise/queries";
import { useLayout, useShowOnMap } from "../shell/layout";
import { useAppState } from "../state/state";
import { copyText } from "../ui/copy";

const t = en.details;

/** Drawings have shapes too, when GDAL reads them. */
const isVector = ({ kind, format }: Details) => kind === "vector" || format === "DXF";

/** Data that can be shown on the map itself, pixel by pixel or shape by shape. */
const canLookInto = (dataset: Details) =>
  dataset.position === "located" &&
  !dataset.drawn_place &&
  dataset.online &&
  (isVector(dataset) || (dataset.kind === "raster" && !!dataset.facts.transform));

/** Where it is, for the people at this computer. A web service has its address. */
export const addressOf = (dataset: Details, isHost: boolean) =>
  factsOf(dataset)
    ? dataset.full_path.replace(/^\w+:(?=https?:)/, "").replace(/#[^#]*$/, "")
    : ((isHost ? null : dataset.network_path) ?? dataset.full_path);

interface Props {
  dataset: Details;
  /** Unless there is nothing to see. */
  onPictures?: () => void;
  onEdit: () => void;
}

/** What one can do with a dataset: the first thing large, the usual ones as a row, the rest in a menu. */
export function Actions({ dataset, onPictures, onEdit }: Props) {
  const [{ map, place }, dispatch] = useAppState();
  const { is_host, may_change } = useAccess();
  const layout = useLayout();
  const showOnMap = useShowOnMap();
  const openFolder = useOpenFolder();
  const make = useMakeMap();
  const add = useAddToMap();
  const setAside = useSetAside();
  const { uid, bounds } = dataset;
  const what = { uids: [uid] };
  const service = factsOf(dataset);
  const lookCloser = () => {
    layout?.open("map");
    dispatch({
      do: "image",
      image: { uid, name: sceneName(dataset), isVector: isVector(dataset) },
    });
  };
  const copy = async () => {
    await copyText(addressOf(dataset, is_host));
    dispatch({ do: "notify", text: service ? en.services.copied : t.copied });
  };
  return (
    <div className="dataset-actions">
      {service && dataset.online && (
        <ShowOnMap
          uid={uid}
          name={shownName(dataset)}
          pictures={isPictures(service.kind)}
          withText
        />
      )}
      {dataset.format !== "PostGIS" && !service && (
        <button type="button" onClick={() => openFolder(dataset.asset_uid)}>
          <FolderOpen size={16} /> {t.openFolder}
        </button>
      )}
      <div className="action-row">
        {layout && !service && canLookInto(dataset) && (
          <Tile
            icon={<ScanSearch size={18} />}
            name={en.image.open}
            hint={isVector(dataset) ? en.vectorLayer.openHint : en.image.openHint}
            onClick={lookCloser}
          />
        )}
        {hasTable(dataset) && (
          <Tile
            icon={<Table2 size={18} />}
            name={t.openTable}
            onClick={() => dispatch({ do: "openTable", uid, name: dataset.name })}
          />
        )}
        {may_change && (
          <Tile
            icon={<MapIcon size={18} />}
            name={en.composer.makeMap}
            hint={en.composer.makeMapHint}
            disabled={make.isPending}
            onClick={() => make.mutate({ what, project: place?.project })}
          />
        )}
        <ExportMenu
          className="tile"
          label={en.exportMenu.one}
          withText
          what={() => what}
          count={1}
          name={shownName(dataset)}
          kind={dataset.kind}
          onPictures={onPictures}
        />
        {may_change && <Tile icon={<Pencil size={18} />} name={t.edit} onClick={onEdit} />}
        <Menu.Root>
          <Menu.Trigger className="tile" aria-label={t.actions} title={t.actions}>
            <Ellipsis size={18} /> <span>{t.moreShort}</span>
          </Menu.Trigger>
          <Menu.Portal>
            <Menu.Content className="menu" align="end" sideOffset={4}>
              {map && may_change && (
                <Menu.Item
                  onSelect={() =>
                    add.mutate(
                      { map, what },
                      { onSuccess: () => dispatch({ do: "workspace", workspace: "maps", map }) },
                    )
                  }
                >
                  <MapPlus size={15} /> {en.composer.addToMap}
                </Menu.Item>
              )}
              {bounds && showOnMap && (
                <Menu.Item onSelect={() => showOnMap(bounds)}>
                  <MapPin size={15} /> {service ? en.webLayers.fit : t.zoom}
                </Menu.Item>
              )}
              {bounds && (
                <Menu.Item
                  onSelect={() =>
                    dispatch({ do: "area", area: { type: "dataset", uid }, name: dataset.name })
                  }
                >
                  <SquaresIntersect size={15} /> {t.overlapping}
                </Menu.Item>
              )}
              <Menu.Item onSelect={copy}>
                <Copy size={15} /> {service ? en.services.copy : t.copyPath}
              </Menu.Item>
              {may_change && !dataset.aside && (
                <Menu.Item onSelect={() => setAside.mutate({ what, aside: true })}>
                  <EyeOff size={15} /> {en.selection.hide}
                </Menu.Item>
              )}
            </Menu.Content>
          </Menu.Portal>
        </Menu.Root>
      </div>
    </div>
  );
}

interface TileProps {
  icon: ReactNode;
  name: string;
  hint?: string;
  disabled?: boolean;
  onClick: () => void;
}

/** An icon with its name below. */
function Tile({ icon, name, hint, disabled, onClick }: TileProps) {
  return (
    <button type="button" className="tile" title={hint} disabled={disabled} onClick={onClick}>
      {icon} <span>{name}</span>
    </button>
  );
}
