import clsx from "clsx";
import React, { useState } from "react";
import { type SiteMessageKey, SiteText } from "../../site-text";
import styles from "./index.module.css";

type Group = "app" | "vendor" | "style";
type SceneId = "compile" | "update" | "cache" | "bundle";

const MODULES: { name: string; group: Group }[] = [
  { name: "App.tsx", group: "app" },
  { name: "Nav.vue", group: "app" },
  { name: "logo.svg", group: "app" },
  { name: "theme.scss", group: "style" },
  { name: "react", group: "vendor" },
  { name: "react-dom", group: "vendor" },
];

const BUNDLES: { name: string; group: Group }[] = [
  { name: "app.js", group: "app" },
  { name: "style.css", group: "style" },
  { name: "vendor.js", group: "vendor" },
];

const SCENES: {
  id: SceneId;
  label: SiteMessageKey;
  description: SiteMessageKey;
  /** Module being compiled. All modules are compiled when it is omitted. */
  changed?: string;
}[] = [
  {
    id: "compile",
    label: "pipeline.compile",
    description: "pipeline.compile.description",
  },
  {
    id: "update",
    label: "pipeline.update",
    description: "pipeline.update.description",
    changed: "App.tsx",
  },
  {
    id: "cache",
    label: "pipeline.cache",
    description: "pipeline.cache.description",
    changed: "theme.scss",
  },
  {
    id: "bundle",
    label: "pipeline.bundle",
    description: "pipeline.bundle.description",
  },
];

const CENTER = 161;
const moduleY = (index: number) => 26 + index * 54;
const bundleY = (index: number) => 53 + index * 108;

/** Illustrates how modules flow through the compiler. It shows no measurements. */
export default function BuildPipeline() {
  const [active, setActive] = useState<SceneId>("compile");
  const scene = SCENES.find((item) => item.id === active) ?? SCENES[0];
  const changedGroup = MODULES.find(
    (item) => item.name === scene.changed
  )?.group;

  return (
    <div className={styles.pipeline}>
      <div className={styles.scenes}>
        {SCENES.map((item) => (
          <button
            key={item.id}
            type="button"
            aria-pressed={item.id === active}
            className={clsx(
              styles.scene,
              item.id === active && styles.sceneActive
            )}
            onClick={() => setActive(item.id)}
          >
            <SiteText id={item.label} />
          </button>
        ))}
      </div>

      <svg
        key={active}
        viewBox="0 0 460 322"
        className={styles.graph}
        data-scene={active}
        aria-hidden="true"
      >
        {MODULES.map((item, index) => {
          const flowing = !scene.changed || scene.changed === item.name;
          const y = moduleY(index);
          return (
            <g key={item.name} data-group={item.group} data-flowing={flowing}>
              <path
                className={styles.track}
                d={`M116,${y} C158,${y} 150,${CENTER} 190,${CENTER}`}
              />
              <path
                className={styles.flow}
                style={{ animationDelay: `${index * -0.35}s` }}
                d={`M116,${y} C158,${y} 150,${CENTER} 190,${CENTER}`}
              />
              <rect
                className={styles.node}
                x="2"
                y={y - 18}
                width="114"
                height="36"
                rx="9"
              />
              <text className={styles.label} x="59" y={y + 5}>
                {item.name}
              </text>
            </g>
          );
        })}

        {BUNDLES.map((item, index) => {
          const flowing = !changedGroup || changedGroup === item.group;
          const y = bundleY(index);
          return (
            <g key={item.name} data-group={item.group} data-flowing={flowing}>
              <path
                className={styles.track}
                d={`M282,${CENTER} C318,${CENTER} 306,${y} 344,${y}`}
              />
              <path
                className={styles.flow}
                style={{ animationDelay: `${index * -0.5}s` }}
                d={`M282,${CENTER} C318,${CENTER} 306,${y} 344,${y}`}
              />
              <rect
                className={styles.node}
                x="344"
                y={y - 23}
                width="114"
                height="46"
                rx="11"
              />
              <text className={styles.label} x="401" y={y + 5}>
                {item.name}
              </text>
            </g>
          );
        })}

        <circle className={styles.halo} cx="236" cy={CENTER} r="58" />
        <rect
          className={styles.core}
          x="190"
          y={CENTER - 46}
          width="92"
          height="92"
          rx="24"
        />
        <text className={styles.coreName} x="236" y={CENTER}>
          Farm
        </text>
        <text className={styles.coreDetail} x="236" y={CENTER + 20}>
          Rust
        </text>
      </svg>

      <p className={styles.description} aria-live="polite">
        <SiteText id={scene.description} />
      </p>
    </div>
  );
}
