import React, { useEffect, useMemo, useRef, useState } from "react";

function formatSpeed(speed) {
  return `${Number(speed).toFixed(2)} km/h`;
}

function parseTimestamp(timestamp) {
  const parsed = new Date(timestamp.replace(" ", "T"));
  return Number.isNaN(parsed.getTime()) ? null : parsed;
}

function formatMonthLabel(date) {
  return new Intl.DateTimeFormat("en-US", {
    month: "long",
    year: "numeric",
  }).format(date);
}

function formatDateLabel(date) {
  return new Intl.DateTimeFormat("en-US", {
    weekday: "long",
    day: "numeric",
    month: "long",
  }).format(date);
}

function formatTimeLabel(date, rawTimestamp) {
  if (!date) {
    return rawTimestamp;
  }

  return new Intl.DateTimeFormat("en-US", {
    hour: "numeric",
    minute: "2-digit",
    second: "2-digit",
    hour12: true,
  }).format(date);
}

async function fetchJson(url) {
  const response = await fetch(url, { cache: "no-store" });
  if (!response.ok) {
    throw new Error(`Request failed: ${response.status}`);
  }

  return response.json();
}

function groupViolations(violations) {
  const groups = new Map();

  violations.forEach((item) => {
    const parsedDate = parseTimestamp(item.timestamp);
    const monthKey = parsedDate
      ? `${parsedDate.getFullYear()}-${parsedDate.getMonth()}`
      : "unknown";
    const dateKey = parsedDate ? parsedDate.toISOString().slice(0, 10) : item.timestamp;

    if (!groups.has(monthKey)) {
      groups.set(monthKey, {
        key: monthKey,
        monthLabel: parsedDate ? formatMonthLabel(parsedDate) : "Unknown Month",
        days: new Map(),
      });
    }

    const monthGroup = groups.get(monthKey);
    if (!monthGroup.days.has(dateKey)) {
      monthGroup.days.set(dateKey, {
        key: dateKey,
        dateLabel: parsedDate ? formatDateLabel(parsedDate) : item.timestamp,
        items: [],
      });
    }

    monthGroup.days.get(dateKey).items.push({ ...item, parsedDate });
  });

  return Array.from(groups.values()).map((monthGroup) => ({
    ...monthGroup,
    days: Array.from(monthGroup.days.values()),
  }));
}

function DashboardView({
  livePanelRef,
  liveData,
  liveError,
  fullscreenActive,
  streamError,
  toggleFullscreen,
  liveStatus,
  statusIsDanger,
  totalViolations,
  onOpenViolations,
}) {
  return (
    <>
      <header className="hero">
        <div>
          <div className="brand-row">
            <img className="brand-logo" src="/assets/lloyds-metals-logo.svg" alt="Lloyds Metals logo" />
          </div>
          <p className="eyebrow">Traffic Monitoring</p>
          <h1>Speed Violation Dashboard</h1>
          <p className="hero-copy">
            Watch the live detection stream, track active vehicles, and jump into the violation archive from one place.
          </p>
          <div className="hero-actions">
            <button className="nav-button primary" type="button" onClick={onOpenViolations}>
              Open Violations
            </button>
          </div>
        </div>
        <div className="hero-stats">
          <div className="stat-card">
            <span>Total Violations</span>
            <strong>{totalViolations}</strong>
          </div>
          <div className="stat-card">
            <span>Live Vehicles</span>
            <strong>{liveData.active_count || 0}</strong>
          </div>
          <div className="stat-card alert">
            <span>Overspeeding</span>
            <strong>{liveData.violating_count || 0}</strong>
          </div>
        </div>
      </header>

      <main className="dashboard-grid dashboard-grid-home">
        <section className="panel live-panel" ref={livePanelRef}>
          <div className="panel-head">
            <div>
              <p className="panel-kicker">Live Detection</p>
              <h2>Camera Stream</h2>
            </div>
            <div className="panel-actions">
              <button
                className="expand-button"
                type="button"
                aria-label={fullscreenActive ? "Exit full screen live feed" : "Expand live feed"}
                onClick={toggleFullscreen}
              >
                {fullscreenActive ? "Exit Full Screen" : "Expand Window"}
              </button>
              <div className={`status-chip ${statusIsDanger ? "danger" : ""}`}>{liveStatus}</div>
            </div>
          </div>
          <div className="video-wrap">
            <img
              src="/video_feed"
              alt="Live detection feed"
              onError={() => streamError.setter(true)}
              onLoad={() => streamError.setter(false)}
            />
          </div>
          <div className="live-meta">
            <p>
              Speed limit: <strong>{liveData.speed_limit_kmh} km/h</strong>
            </p>
            <p>
              Last updated: <strong>{liveData.timestamp || "-"}</strong>
            </p>
          </div>
        </section>

        <section className="panel tracks-panel">
          <div className="panel-head">
            <div>
              <p className="panel-kicker">Live Detection</p>
              <h2>Active Vehicles</h2>
            </div>
          </div>
          {liveError ? (
            <div className="track-list empty-state">Live detection data is unavailable.</div>
          ) : liveData.active_tracks?.length ? (
            <div className="track-list">
              {liveData.active_tracks.map((track) => (
                <article key={track.track_id} className={`track-card ${track.is_violating ? "violation" : ""}`}>
                  <div className="track-card-header">
                    <strong>Vehicle ID {track.track_id}</strong>
                    <strong>{formatSpeed(track.speed_kmh)}</strong>
                  </div>
                  <div className="track-badges">
                    <span className={`badge ${track.is_violating ? "danger" : ""}`}>
                      {track.is_violating ? "Violation" : "Normal"}
                    </span>
                    {track.in_snapshot_zone ? <span className="badge">In Capture Zone</span> : null}
                  </div>
                </article>
              ))}
            </div>
          ) : (
            <div className="track-list empty-state">No vehicles inside the ROI right now.</div>
          )}
        </section>
      </main>
    </>
  );
}

function ViolationsView({
  groupedViolations,
  selectedMonthKey,
  selectedDateKey,
  selectedItem,
  violationsError,
  onBack,
  onSelectMonth,
  onSelectDate,
  onSelectItem,
}) {
  const selectedMonth = groupedViolations.find((month) => month.key === selectedMonthKey) || groupedViolations[0];
  const selectedDay = selectedMonth?.days.find((day) => day.key === selectedDateKey) || selectedMonth?.days[0];

  return (
    <>
      <header className="subpage-hero">
        <div>
          <p className="eyebrow">Violation Archive</p>
          <h1 className="subpage-title">Saved Log Files</h1>
          <p className="hero-copy">
            Browse the saved violations like a folder system, grouped by month and then by date.
          </p>
        </div>
        <div className="hero-actions">
          <button className="nav-button" type="button" onClick={onBack}>
            Back To Home
          </button>
        </div>
      </header>

      <main className="archive-layout">
        <section className="panel folder-panel">
          <div className="panel-head">
            <div>
              <p className="panel-kicker">Folders</p>
              <h2>Month View</h2>
            </div>
          </div>
          {violationsError ? (
            <div className="empty-state">Unable to load violation log.</div>
          ) : groupedViolations.length ? (
            <div className="folder-list">
              {groupedViolations.map((month) => (
                <button
                  key={month.key}
                  className={`folder-item ${month.key === selectedMonthKey ? "active" : ""}`}
                  type="button"
                  onClick={() => onSelectMonth(month.key)}
                >
                  <span className="folder-icon">Folder</span>
                  <strong>{month.monthLabel}</strong>
                  <span>{month.days.length} day groups</span>
                </button>
              ))}
            </div>
          ) : (
            <div className="empty-state">No violation snapshots saved yet.</div>
          )}
        </section>

        <section className="panel calendar-panel">
          <div className="panel-head">
            <div>
              <p className="panel-kicker">Files</p>
              <h2>Date Calendar</h2>
            </div>
          </div>
          {selectedMonth && selectedMonth.days.length ? (
            <div className="calendar-grid">
              {selectedMonth.days.map((day) => {
                const date = day.items[0]?.parsedDate || parseTimestamp(day.key);
                const calendarDay = date
                  ? new Intl.DateTimeFormat("en-US", { day: "numeric" }).format(date)
                  : "--";
                const weekday = date
                  ? new Intl.DateTimeFormat("en-US", { weekday: "short" }).format(date)
                  : "Day";

                return (
                  <button
                    key={day.key}
                    className={`calendar-card ${day.key === selectedDateKey ? "active" : ""}`}
                    type="button"
                    onClick={() => onSelectDate(selectedMonth.key, day.key)}
                  >
                    <span className="calendar-weekday">{weekday}</span>
                    <strong className="calendar-day">{calendarDay}</strong>
                    <span className="calendar-label">{day.dateLabel}</span>
                    <span className="calendar-count">{day.items.length} snapshots</span>
                  </button>
                );
              })}
            </div>
          ) : (
            <div className="empty-state">Choose a month to view saved dates.</div>
          )}
        </section>

        <section className="panel archive-detail-panel">
          <div className="panel-head">
            <div>
              <p className="panel-kicker">Vehicle Details</p>
              <h2>{selectedDay ? selectedDay.dateLabel : "No Day Selected"}</h2>
            </div>
          </div>
          {selectedDay?.items.length ? (
            <div className="archive-record-list">
              {selectedDay.items.map((item) => {
                const itemKey = `${item.track_id}-${item.timestamp}-${item.snapshot_url || "no-image"}`;
                const activeKey = selectedItem
                  ? `${selectedItem.track_id}-${selectedItem.timestamp}-${selectedItem.snapshot_url || "no-image"}`
                  : null;
                const isActive = itemKey === activeKey;

                return (
                  <article key={itemKey} className={`record-row ${isActive ? "active" : ""}`}>
                    <button
                      className={`record-item ${isActive ? "active" : ""}`}
                      type="button"
                      onClick={() => onSelectItem(item)}
                    >
                      <strong>Vehicle ID {item.track_id}</strong>
                      <span>{formatTimeLabel(item.parsedDate, item.timestamp)}</span>
                      <span>{formatSpeed(item.speed_kmh)}</span>
                    </button>
                    {isActive ? (
                      <div className="record-inline-detail">
                        <div className="record-preview">
                          <img
                            className="record-preview-image"
                            src={item.snapshot_url}
                            alt={`Violation snapshot for vehicle ${item.track_id}`}
                          />
                        </div>
                      </div>
                    ) : null}
                  </article>
                );
              })}
            </div>
          ) : (
            <div className="empty-state">Choose a date to view saved snapshots.</div>
          )}
        </section>
      </main>
    </>
  );
}

export default function App() {
  const livePanelRef = useRef(null);
  const [view, setView] = useState("home");
  const [liveData, setLiveData] = useState({
    status: "starting",
    timestamp: null,
    speed_limit_kmh: 15,
    active_tracks: [],
    active_count: 0,
    violating_count: 0,
  });
  const [violations, setViolations] = useState([]);
  const [violationsError, setViolationsError] = useState(false);
  const [liveError, setLiveError] = useState(false);
  const [streamError, setStreamError] = useState(false);
  const [fullscreenActive, setFullscreenActive] = useState(false);
  const [selectedMonthKey, setSelectedMonthKey] = useState(null);
  const [selectedDateKey, setSelectedDateKey] = useState(null);
  const [selectedRecordKey, setSelectedRecordKey] = useState(null);

  useEffect(() => {
    let cancelled = false;

    const loadViolations = async () => {
      try {
        const data = await fetchJson("/api/violations");
        if (cancelled) {
          return;
        }

        setViolations(data.violations || []);
        setViolationsError(false);
      } catch (error) {
        if (!cancelled) {
          setViolationsError(true);
        }
      }
    };

    loadViolations();
    const intervalId = window.setInterval(loadViolations, 5000);

    return () => {
      cancelled = true;
      window.clearInterval(intervalId);
    };
  }, []);

  useEffect(() => {
    let cancelled = false;

    const loadLive = async () => {
      try {
        const data = await fetchJson("/api/live");
        if (cancelled) {
          return;
        }

        setLiveData(data);
        setLiveError(false);
      } catch (error) {
        if (!cancelled) {
          setLiveError(true);
        }
      }
    };

    loadLive();
    const intervalId = window.setInterval(loadLive, 1000);

    return () => {
      cancelled = true;
      window.clearInterval(intervalId);
    };
  }, []);

  useEffect(() => {
    const handleFullscreenChange = () => {
      setFullscreenActive(document.fullscreenElement === livePanelRef.current);
    };

    document.addEventListener("fullscreenchange", handleFullscreenChange);
    handleFullscreenChange();

    return () => {
      document.removeEventListener("fullscreenchange", handleFullscreenChange);
    };
  }, []);

  const groupedViolations = useMemo(() => groupViolations(violations), [violations]);

  useEffect(() => {
    if (!groupedViolations.length) {
      setSelectedMonthKey(null);
      setSelectedDateKey(null);
      setSelectedRecordKey(null);
      return;
    }

    const activeMonth = groupedViolations.find((month) => month.key === selectedMonthKey) || groupedViolations[0];
    const activeDay = activeMonth.days.find((day) => day.key === selectedDateKey) || activeMonth.days[0];
    const activeRecord =
      activeDay.items.find(
        (item) =>
          `${item.track_id}-${item.timestamp}-${item.snapshot_url || "no-image"}` === selectedRecordKey
      ) || activeDay.items[0];

    setSelectedMonthKey(activeMonth.key);
    setSelectedDateKey(activeDay?.key || null);
    setSelectedRecordKey(
      activeRecord
        ? `${activeRecord.track_id}-${activeRecord.timestamp}-${activeRecord.snapshot_url || "no-image"}`
        : null
    );
  }, [groupedViolations, selectedMonthKey, selectedDateKey, selectedRecordKey]);

  const selectedMonth = groupedViolations.find((month) => month.key === selectedMonthKey) || null;
  const selectedDay = selectedMonth?.days.find((day) => day.key === selectedDateKey) || null;
  const selectedItem =
    selectedDay?.items.find(
      (item) => `${item.track_id}-${item.timestamp}-${item.snapshot_url || "no-image"}` === selectedRecordKey
    ) || null;

  const liveStatus = liveError
    ? "connection error"
    : streamError
      ? "stream unavailable"
      : (liveData.status || "unknown").replaceAll("_", " ");
  const statusIsDanger = liveError || streamError || liveData.status !== "running";

  const toggleFullscreen = async () => {
    try {
      if (document.fullscreenElement === livePanelRef.current) {
        await document.exitFullscreen();
        return;
      }

      await livePanelRef.current?.requestFullscreen();
    } catch (error) {
      setStreamError(true);
    }
  };

  const handleSelectMonth = (monthKey) => {
    const month = groupedViolations.find((item) => item.key === monthKey);
    setSelectedMonthKey(monthKey);
    setSelectedDateKey(month?.days[0]?.key || null);
    const firstItem = month?.days[0]?.items[0] || null;
    setSelectedRecordKey(
      firstItem ? `${firstItem.track_id}-${firstItem.timestamp}-${firstItem.snapshot_url || "no-image"}` : null
    );
  };

  const handleSelectDate = (monthKey, dateKey) => {
    const month = groupedViolations.find((item) => item.key === monthKey);
    const day = month?.days.find((item) => item.key === dateKey);
    setSelectedMonthKey(monthKey);
    setSelectedDateKey(dateKey);
    const firstItem = day?.items[0] || null;
    setSelectedRecordKey(
      firstItem ? `${firstItem.track_id}-${firstItem.timestamp}-${firstItem.snapshot_url || "no-image"}` : null
    );
  };

  const handleSelectItem = (item) => {
    setSelectedRecordKey(`${item.track_id}-${item.timestamp}-${item.snapshot_url || "no-image"}`);
  };

  return (
    <div className="page-shell">
      {view === "home" ? (
        <DashboardView
          livePanelRef={livePanelRef}
          liveData={liveData}
          liveError={liveError}
          fullscreenActive={fullscreenActive}
          streamError={{ value: streamError, setter: setStreamError }}
          toggleFullscreen={toggleFullscreen}
          liveStatus={liveStatus}
          statusIsDanger={statusIsDanger}
          totalViolations={violations.length}
          onOpenViolations={() => setView("violations")}
        />
      ) : (
        <ViolationsView
          groupedViolations={groupedViolations}
          selectedMonthKey={selectedMonthKey}
          selectedDateKey={selectedDateKey}
          selectedItem={selectedItem}
          violationsError={violationsError}
          onBack={() => setView("home")}
          onSelectMonth={handleSelectMonth}
          onSelectDate={handleSelectDate}
          onSelectItem={handleSelectItem}
        />
      )}
    </div>
  );
}
