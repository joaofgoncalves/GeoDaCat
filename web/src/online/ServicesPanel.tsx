import * as Menu from "@radix-ui/react-dropdown-menu";
import {
  Check,
  ChevronRight,
  Ellipsis,
  Eye,
  Globe,
  Plus,
  TriangleAlert,
  Unplug,
} from "lucide-react";
import { type FormEvent, useId, useState } from "react";
import type { ShelvedLayer, Source } from "../api/client";
import { useScanSource, useSources } from "../api/queries";
import { en, number } from "../i18n/en";
import { useAccess } from "../network/access";
import { useLayout } from "../shell/layout";
import { RemoveDialog } from "../sources/SourceDialogs";
import { useAppState } from "../state/state";
import { copyText } from "../ui/copy";
import { Dialog } from "../ui/Dialog";
import { useFold } from "../ui/Fold";
import { KindIcon } from "../ui/KindIcon";
import { PanelSection } from "../ui/PanelSection";
import { TreeRow } from "../ui/TreeRow";
import { Opened, useOpened } from "../ui/useOpened";
import { AddServiceDialog } from "./AddServiceDialog";
import { shelved, shelvesOf } from "./choosing";
import { isPictures } from "./facts";
import { useChangeService, useServiceLayers } from "./queries";
import { ServiceDialog } from "./ServiceDialog";
import { isShown, shownLayers, toggle } from "./shown";

const t = en.services;
const FIRST = 40; // layers listed in the sidebar; the results list all of them

/** Layers that others publish on the web, below the folders of one's own. */
export function ServicesPanel() {
  const services = useSources().data?.filter((one) => one.service);
  const { is_host } = useAccess();
  const opened = useState<ReadonlySet<string>>(new Set());
  const [adding, setAdding] = useState(false);
  if (!services || (services.length === 0 && !is_host)) return null;
  const add = is_host && (
    <button
      type="button"
      className="icon-button"
      aria-label={t.add}
      title={t.add}
      onClick={() => setAdding(true)}
    >
      <Plus size={14} />
    </button>
  );
  return (
    <PanelSection id="services" title={t.title} tools={add}>
      <Opened value={opened}>
        {services.length === 0 ? (
          <p className="quiet pad">
            {t.empty}{" "}
            <button type="button" className="text-button" onClick={() => setAdding(true)}>
              {t.addFirst}
            </button>
          </p>
        ) : (
          <ul className="tree services">
            {shelved(services).map(({ shelf, services: members }) => (
              <Shelf key={shelf} name={shelf} services={members} />
            ))}
          </ul>
        )}
      </Opened>
      {adding && <AddServiceDialog onClose={() => setAdding(false)} />}
    </PanelSection>
  );
}

function Shelf({ name, services }: { name: string; services: Source[] }) {
  const [renaming, setRenaming] = useState(false);
  const [open, setOpen] = useFold(`shelf.${name}`);
  const { is_host } = useAccess();
  return (
    <>
      {name && (
        <li className="place shelf">
          <button
            type="button"
            className="shelf-name"
            aria-expanded={open}
            onClick={() => setOpen(!open)}
          >
            <ChevronRight size={13} />
            <span className="name">{name}</span>
            {!open && <span className="count">{number(services.length)}</span>}
          </button>
          {is_host && (
            <button
              type="button"
              className="icon-button row-menu"
              aria-label={t.renameShelf(name)}
              title={t.renameShelf(name)}
              onClick={() => setRenaming(true)}
            >
              <Ellipsis size={14} />
            </button>
          )}
        </li>
      )}
      {(open || !name) &&
        services.map((service) => <ServiceNode key={service.id} service={service} />)}
      {renaming && (
        <ShelfDialog name={name} services={services} onClose={() => setRenaming(false)} />
      )}
    </>
  );
}

/** A name for a group, or for a new one. */
function ShelfDialog({
  name,
  services,
  onClose,
}: {
  name: string;
  services: Source[];
  onClose: () => void;
}) {
  const id = useId();
  const [text, setText] = useState(name);
  const change = useChangeService();
  const move = async (shelf: string) => {
    for (const { id: service } of services) await change.mutateAsync({ id: service, shelf });
    onClose();
  };
  const submit = (event: FormEvent) => {
    event.preventDefault();
    move(text.trim());
  };
  return (
    <Dialog title={name ? t.shelf.rename : t.shelf.new} open onClose={onClose}>
      <form onSubmit={submit}>
        <div className="field">
          <label htmlFor={id}>{t.shelf.name}</label>
          <input
            id={id}
            value={text}
            required
            maxLength={100}
            onChange={(event) => setText(event.target.value)}
          />
          {!name && <small>{t.shelf.hint}</small>}
        </div>
        {change.error && (
          <p className="bad" role="alert">
            {change.error.message}
          </p>
        )}
        <footer>
          {name && (
            <button
              type="button"
              className="plain start"
              disabled={change.isPending}
              onClick={() => move("")}
            >
              {t.shelf.dissolve}
            </button>
          )}
          <button type="button" className="plain" onClick={onClose}>
            {en.cancel}
          </button>
          <button type="submit" disabled={change.isPending}>
            {en.options.save}
          </button>
        </footer>
      </form>
    </Dialog>
  );
}

type OpenDialog = "edit" | "remove" | "shelf" | null;

function ServiceNode({ service }: { service: Source }) {
  const [state, dispatch] = useAppState();
  const [open, toggleOpen] = useOpened(`service-${service.id}`);
  const [dialog, setDialog] = useState<OpenDialog>(null);
  const scan = useScanSource();
  const { may_change } = useAccess();
  const { service: kind, last_scan, activity } = service;
  if (!kind) return null;
  const go = () =>
    dispatch({ do: "go", place: { source: service.id, folder: null, trail: [service.name] } });
  const isBusy = activity === "listing" || activity === "reading";
  const close = () => setDialog(null);
  return (
    <li>
      <TreeRow
        icon={<Globe size={15} />}
        name={service.name}
        title={`${service.name}\n${addressOf(service)}`}
        badge={<abbr title={t.kinds[kind].about}>{t.kinds[kind].short}</abbr>}
        count={service.datasets}
        current={state.place?.source === service.id}
        onSelect={go}
        open={open}
        onToggle={service.datasets > 0 ? toggleOpen : undefined}
        toggleLabel={t.expand(service.name)}
      >
        <ServiceMenu service={service} onOpen={setDialog} />
      </TreeRow>
      {isBusy && (
        <p className="source-note" role="status">
          {service.datasets === 0 || activity === "listing" ? t.asking : t.reading(service.to_read)}
        </p>
      )}
      {!service.online && !isBusy && (
        <p className="source-note">
          <Unplug size={13} />
          <span title={last_scan?.problem ?? undefined}>{last_scan?.problem ?? t.away}</span>
          {may_change && (
            <button
              type="button"
              className="text-button"
              onClick={() => scan.mutate({ id: service.id })}
            >
              {t.again}
            </button>
          )}
        </p>
      )}
      {service.missing > 0 && service.online && (
        <p className="source-note">
          <TriangleAlert size={13} /> {t.gone(service.missing)}
        </p>
      )}
      {open && <Layers service={service} pictures={isPictures(kind)} onAll={go} />}
      {dialog === "edit" && <ServiceDialog service={service} onClose={close} />}
      {dialog === "remove" && <RemoveDialog source={service} onClose={close} />}
      {dialog === "shelf" && <ShelfDialog name="" services={[service]} onClose={close} />}
    </li>
  );
}

const addressOf = (service: Source) => service.path.slice(service.path.indexOf(":") + 1);

function ServiceMenu({
  service,
  onOpen,
}: {
  service: Source;
  onOpen: (dialog: OpenDialog) => void;
}) {
  const scan = useScanSource();
  const change = useChangeService();
  const shelves = shelvesOf(useSources().data);
  const { is_host, may_change } = useAccess();
  const [, dispatch] = useAppState();
  const copy = async () => {
    await copyText(addressOf(service));
    dispatch({ do: "notify", text: t.copied });
  };
  return (
    <Menu.Root>
      <Menu.Trigger
        className="icon-button row-menu"
        aria-label={en.sources.actions(service.name)}
        title={en.sources.actions(service.name)}
      >
        <Ellipsis size={15} />
      </Menu.Trigger>
      <Menu.Portal>
        <Menu.Content className="menu" align="start">
          {is_host && <Menu.Item onSelect={() => onOpen("edit")}>{t.edit}</Menu.Item>}
          {is_host && (
            <Menu.Sub>
              <Menu.SubTrigger>
                {t.move} <ChevronRight size={13} />
              </Menu.SubTrigger>
              <Menu.Portal>
                <Menu.SubContent className="menu">
                  <Menu.RadioGroup
                    value={service.shelf}
                    onValueChange={(shelf) => change.mutate({ id: service.id, shelf })}
                  >
                    {["", ...shelves].map((shelf) => (
                      <Menu.RadioItem key={shelf} value={shelf}>
                        <span className="mark">
                          <Menu.ItemIndicator>
                            <Check size={13} />
                          </Menu.ItemIndicator>
                        </span>
                        {shelf || t.shelf.none}
                      </Menu.RadioItem>
                    ))}
                  </Menu.RadioGroup>
                  <Menu.Separator />
                  <Menu.Item onSelect={() => onOpen("shelf")}>{t.shelf.newMenu}</Menu.Item>
                </Menu.SubContent>
              </Menu.Portal>
            </Menu.Sub>
          )}
          {may_change && (
            <Menu.Item onSelect={() => scan.mutate({ id: service.id })}>{t.refresh}</Menu.Item>
          )}
          <Menu.Item onSelect={copy}>{t.copy}</Menu.Item>
          {may_change && (
            <>
              <Menu.Separator />
              <Menu.Item onSelect={() => onOpen("remove")}>{en.sources.remove}</Menu.Item>
            </>
          )}
        </Menu.Content>
      </Menu.Portal>
    </Menu.Root>
  );
}

function Layers({
  service,
  pictures,
  onAll,
}: {
  service: Source;
  pictures: boolean;
  onAll: () => void;
}) {
  const layers = useServiceLayers(service.id).data;
  const [all, setAll] = useState(false);
  if (!layers) return null;
  const listed = all ? layers : layers.slice(0, FIRST);
  let folder = "";
  return (
    <ul className="service-layers">
      {listed.map((layer) => {
        const heading = layer.folder !== folder ? layer.folder : "";
        folder = layer.folder;
        return <LayerRow key={layer.uid} layer={layer} pictures={pictures} heading={heading} />;
      })}
      {layers.length > listed.length && (
        <li className="more">
          <button type="button" className="text-button" onClick={() => setAll(true)}>
            {t.more(layers.length - listed.length)}
          </button>
          <button type="button" className="text-button" onClick={onAll}>
            {t.inResults}
          </button>
        </li>
      )}
    </ul>
  );
}

function LayerRow({
  layer,
  pictures,
  heading,
}: {
  layer: ShelvedLayer;
  pictures: boolean;
  heading: string;
}) {
  const [state, dispatch] = useAppState();
  const isReady = layer.state === "ready";
  return (
    <>
      {heading && <li className="layer-folder">{heading.replaceAll("/", " › ")}</li>}
      <li className={isReady ? "" : "unready"} title={layer.problem ?? undefined}>
        <div className={state.selected === layer.uid ? "row current" : "row"}>
          <button
            type="button"
            className="row-name"
            title={layer.title}
            disabled={!isReady && layer.state !== "gone"}
            aria-current={state.selected === layer.uid ? "true" : undefined}
            onClick={() => dispatch({ do: "select", uid: layer.uid })}
          >
            {isReady ? (
              <KindIcon kind={layer.kind as never} size={14} />
            ) : (
              <TriangleAlert size={14} />
            )}
            <span className="name">{layer.title}</span>
          </button>
          {isReady && <ShowOnMap uid={layer.uid} name={layer.title} pictures={pictures} />}
        </div>
      </li>
    </>
  );
}

/** The eye that lays a layer on the map of the catalogue, or takes it away. */
export function ShowOnMap({
  uid,
  name,
  pictures,
  withText = false,
}: {
  uid: string;
  name: string;
  pictures: boolean;
  withText?: boolean;
}) {
  const [state, dispatch] = useAppState();
  const layout = useLayout();
  const list = shownLayers.use();
  if (!layout) return null; // narrow windows have no map
  const isOn = pictures ? isShown(list, uid) : state.image?.uid === uid;
  const act = () => {
    if (!isOn) layout.open("map");
    if (pictures) toggle(uid, name);
    else dispatch({ do: "image", image: isOn ? null : { uid, name, isVector: true } });
  };
  if (withText) {
    return (
      <button type="button" aria-pressed={isOn} className={isOn ? "plain" : ""} onClick={act}>
        <Eye size={15} /> {isOn ? t.offMap : t.onMap}
      </button>
    );
  }
  return (
    <button
      type="button"
      className={isOn ? "icon-button eye on" : "icon-button eye"}
      aria-pressed={isOn}
      aria-label={t.eye(name)}
      title={isOn ? t.offMap : t.onMap}
      onClick={act}
    >
      <Eye size={14} />
    </button>
  );
}
