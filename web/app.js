(function () {
  "use strict";

  var els = {
    app: document.getElementById("app"),
    errorBanner: document.getElementById("error-banner"),
    solvedBanner: document.getElementById("solved-banner"),
    puzzleSelect: document.getElementById("puzzle-select"),
    timer: document.getElementById("timer"),
    grid: document.getElementById("grid"),
    activeClue: document.getElementById("active-clue"),
    acrossList: document.getElementById("across-list"),
    downList: document.getElementById("down-list"),
    aiPanel: document.getElementById("ai-panel"),
    aiTableWrap: document.getElementById("ai-table-wrap"),
    btnCheckWord: document.getElementById("btn-check-word"),
    btnRevealWord: document.getElementById("btn-reveal-word"),
    btnCheckPuzzle: document.getElementById("btn-check-puzzle"),
    btnClear: document.getElementById("btn-clear"),
    puzzleNote: document.getElementById("puzzle-note")
  };

  var state = null;
  var timerInterval = null;

  function showError(message) {
    els.errorBanner.textContent = message;
    els.errorBanner.hidden = false;
    els.app.hidden = true;
    els.aiPanel.hidden = true;
  }

  function clearError() {
    els.errorBanner.hidden = true;
    els.errorBanner.textContent = "";
  }

  function pad2(n) {
    return n < 10 ? "0" + n : "" + n;
  }

  function formatTime(ms) {
    var totalSeconds = Math.floor(ms / 1000);
    var m = Math.floor(totalSeconds / 60);
    var s = totalSeconds % 60;
    return pad2(m) + ":" + pad2(s);
  }

  function startTimer() {
    stopTimer();
    state.startTime = Date.now();
    els.timer.textContent = "00:00";
    timerInterval = setInterval(function () {
      els.timer.textContent = formatTime(Date.now() - state.startTime);
    }, 500);
  }

  function stopTimer() {
    if (timerInterval) {
      clearInterval(timerInterval);
      timerInterval = null;
    }
  }

  // ---------- Loading ----------

  // Two indexes: puzzles/index.json holds the final puzzles (written by
  // `run.py final`, which overwrites it), puzzles/training/index.json holds
  // training-round puzzles (curated by hand, never touched by `final`).
  // Either may be missing or empty; only both failing is an error.
  var FINAL_GROUP = "Final puzzles";
  var INDEXES = [
    { url: "puzzles/index.json", group: FINAL_GROUP },
    { url: "puzzles/training/index.json", group: "Training rounds" }
  ];

  function fetchIndex(spec) {
    return fetch(spec.url)
      .then(function (res) {
        if (!res.ok) throw new Error("HTTP " + res.status);
        return res.json();
      })
      .then(function (list) {
        if (!Array.isArray(list)) throw new Error("index is not a list");
        return list.filter(function (e) { return e && typeof e.file === "string"; })
          .map(function (e) {
            return {
              file: e.file,
              puzzle_id: String(e.puzzle_id || ""),
              news_date: String(e.news_date || ""),
              group: typeof e.group === "string" && e.group ? e.group : spec.group,
              label: typeof e.label === "string" ? e.label : ""
            };
          });
      })
      .catch(function (err) {
        console.error(spec.url, err);
        return null;
      });
  }

  function loadIndex() {
    Promise.all(INDEXES.map(fetchIndex)).then(function (lists) {
      if (lists.every(function (l) { return l === null; })) {
        showError("We couldn't load the puzzle list (web/puzzles/index.json). Please check back later.");
        return;
      }
      var entries = [];
      lists.forEach(function (l) { if (l) entries = entries.concat(l); });
      var first = populatePuzzlePicker(entries);
      if (!first) {
        showError("No puzzles are published yet. Please check back later.");
        return;
      }
      els.puzzleSelect.value = first.file;
      loadPuzzle(first.file);
    });
  }

  function byDateDesc(a, b) {
    if (a.news_date === b.news_date) return a.file < b.file ? 1 : -1;
    return a.news_date < b.news_date ? 1 : -1;
  }

  // Builds one <optgroup> per group (finals first, then the rest in index
  // order). An empty finals group shows a disabled "coming soon" option.
  // Returns the entry to open first: the newest final, else the newest
  // puzzle of the first non-empty group.
  function populatePuzzlePicker(entries) {
    var groups = [FINAL_GROUP];
    entries.forEach(function (e) {
      if (groups.indexOf(e.group) === -1) groups.push(e.group);
    });
    els.puzzleSelect.innerHTML = "";
    var first = null;
    groups.forEach(function (g) {
      var members = entries.filter(function (e) { return e.group === g; });
      if (g === FINAL_GROUP) members.sort(byDateDesc);
      var og = document.createElement("optgroup");
      og.label = g;
      if (!members.length) {
        var none = document.createElement("option");
        none.disabled = true;
        none.value = "";
        none.textContent = "Coming soon";
        og.appendChild(none);
      }
      members.forEach(function (entry) {
        var opt = document.createElement("option");
        opt.value = entry.file;
        opt.textContent = entry.label || (entry.news_date + " — " + entry.puzzle_id);
        og.appendChild(opt);
        if (!first) first = entry;
      });
      els.puzzleSelect.appendChild(og);
    });
    if (first && first.group !== FINAL_GROUP) {
      var training = entries.filter(function (e) { return e.group === first.group; });
      first = training.slice().sort(byDateDesc)[0];
    }
    els.puzzleSelect.onchange = function () {
      if (els.puzzleSelect.value) loadPuzzle(els.puzzleSelect.value);
    };
    return first;
  }

  var TRAINING_NOTE = "Training-round puzzle: made while the creator was still learning. " +
    "Some contain creator bugs that were fixed before the final run (e.g. a truncated answer).";

  function showPuzzleNote(file) {
    if (!els.puzzleNote) return;
    var opt = els.puzzleSelect.querySelector('option[value="' + (window.CSS && CSS.escape ? CSS.escape(file) : file) + '"]');
    var group = opt && opt.parentNode && opt.parentNode.label;
    els.puzzleNote.textContent = group && group !== FINAL_GROUP ? TRAINING_NOTE : "";
    els.puzzleNote.hidden = !els.puzzleNote.textContent;
  }

  function loadPuzzle(file) {
    clearError();
    showPuzzleNote(file);
    els.solvedBanner.hidden = true;
    stopTimer();
    fetch("puzzles/" + file)
      .then(function (res) {
        if (!res.ok) throw new Error("HTTP " + res.status);
        return res.json();
      })
      .then(function (data) {
        buildState(data);
        render();
        startTimer();
      })
      .catch(function (err) {
        console.error(err);
        showError("This puzzle (" + file + ") couldn't be loaded or is invalid. Try a different puzzle.");
      });
  }

  // ---------- Build state from puzzle JSON ----------

  function buildState(puzzle) {
    if (!puzzle || !Array.isArray(puzzle.grid) || !Array.isArray(puzzle.words)) {
      throw new Error("malformed puzzle data");
    }
    var rows = puzzle.grid.length;
    var cols = puzzle.grid[0].length;
    var blocked = puzzle.grid.map(function (rowStr) {
      return rowStr.split("").map(function (ch) { return ch === "#"; });
    });

    var numbers = [];
    for (var r = 0; r < rows; r++) numbers.push(new Array(cols).fill(null));

    var n = 0;
    for (r = 0; r < rows; r++) {
      for (var c = 0; c < cols; c++) {
        if (blocked[r][c]) continue;
        var startsAcross = (c === 0 || blocked[r][c - 1]) &&
          (c + 1 < cols && !blocked[r][c + 1]);
        var startsDown = (r === 0 || blocked[r - 1][c]) &&
          (r + 1 < rows && !blocked[r + 1][c]);
        if (startsAcross || startsDown) {
          n++;
          numbers[r][c] = n;
        }
      }
    }

    var cellWords = [];
    for (r = 0; r < rows; r++) {
      var row = [];
      for (c = 0; c < cols; c++) row.push({ across: null, down: null });
      cellWords.push(row);
    }

    var words = puzzle.words.map(function (w) {
      var r0 = w.row - 1;
      var c0 = w.col - 1;
      var cells = [];
      for (var i = 0; i < w.answer.length; i++) {
        if (w.direction === "across") cells.push([r0, c0 + i]);
        else cells.push([r0 + i, c0]);
      }
      var word = {
        id: w.id,
        direction: w.direction,
        row: r0,
        col: c0,
        answer: w.answer.toUpperCase(),
        clue: w.clue,
        source: w.source,
        cells: cells,
        number: numbers[r0] ? numbers[r0][c0] : null
      };
      cells.forEach(function (cell) {
        cellWords[cell[0]][cell[1]][w.direction] = word;
      });
      return word;
    });

    var across = words.filter(function (w) { return w.direction === "across"; })
      .sort(function (a, b) { return (a.number || 0) - (b.number || 0); });
    var down = words.filter(function (w) { return w.direction === "down"; })
      .sort(function (a, b) { return (a.number || 0) - (b.number || 0); });

    var userGrid = [];
    for (r = 0; r < rows; r++) userGrid.push(new Array(cols).fill(""));

    state = {
      puzzle: puzzle,
      rows: rows,
      cols: cols,
      blocked: blocked,
      numbers: numbers,
      cellWords: cellWords,
      words: words,
      across: across,
      down: down,
      userGrid: userGrid,
      solvedIds: new Set(),
      revealedIds: new Set(),
      selected: null,
      inputs: [],
      startTime: Date.now()
    };
  }

  // ---------- Rendering ----------

  function render() {
    renderGrid();
    renderClueList(els.acrossList, state.across);
    renderClueList(els.downList, state.down);
    renderAiPanel();
    els.app.hidden = false;
    els.aiPanel.hidden = !(state.puzzle.plays && state.puzzle.plays.length);

    var firstWord = state.across[0] || state.down[0];
    if (firstWord) {
      selectWord(firstWord);
    }
  }

  function renderGrid() {
    els.grid.innerHTML = "";
    els.grid.style.gridTemplateColumns = "repeat(" + state.cols + ", 1fr)";
    els.grid.setAttribute("aria-rowcount", String(state.rows));
    els.grid.setAttribute("aria-colcount", String(state.cols));
    state.inputs = [];

    for (var r = 0; r < state.rows; r++) {
      var inputRow = [];
      for (var c = 0; c < state.cols; c++) {
        var cellDiv = document.createElement("div");
        cellDiv.className = "cell";
        cellDiv.setAttribute("role", "gridcell");

        if (state.blocked[r][c]) {
          cellDiv.classList.add("block");
          cellDiv.setAttribute("aria-hidden", "true");
          inputRow.push(null);
        } else {
          if (state.numbers[r][c]) {
            var numSpan = document.createElement("span");
            numSpan.className = "num";
            numSpan.textContent = state.numbers[r][c];
            cellDiv.appendChild(numSpan);
          }
          var input = document.createElement("input");
          input.type = "text";
          input.maxLength = 1;
          input.autocomplete = "off";
          input.setAttribute("autocapitalize", "characters");
          input.setAttribute("spellcheck", "false");
          input.setAttribute("inputmode", "text");
          input.dataset.r = r;
          input.dataset.c = c;
          input.value = state.userGrid[r][c];
          input.setAttribute("aria-label", cellAriaLabel(r, c));

          input.addEventListener("click", onCellClick);
          input.addEventListener("focus", function (ev) { ev.target.select(); });
          input.addEventListener("input", onCellInput);
          input.addEventListener("keydown", onCellKeydown);

          cellDiv.appendChild(input);
          inputRow.push(input);
        }
        els.grid.appendChild(cellDiv);
      }
      state.inputs.push(inputRow);
    }
    applySolvedStyling();
  }

  function cellAriaLabel(r, c) {
    var across = state.cellWords[r][c].across;
    var down = state.cellWords[r][c].down;
    var parts = ["Row " + (r + 1) + " Column " + (c + 1)];
    if (across) parts.push("Across " + across.number + ": " + across.clue);
    if (down) parts.push("Down " + down.number + ": " + down.clue);
    return parts.join(". ");
  }

  function renderClueList(listEl, words) {
    listEl.innerHTML = "";
    words.forEach(function (w) {
      var li = document.createElement("li");
      li.dataset.id = w.id;
      var btn = document.createElement("button");
      btn.type = "button";
      btn.className = "clue-btn";
      btn.innerHTML = "<span class=\"num\">" + w.number + ".</span><span class=\"clue-text\"></span>";
      btn.querySelector(".clue-text").textContent = w.clue;
      btn.addEventListener("click", function () {
        selectWord(w);
      });
      li.appendChild(btn);

      var sourceLine = document.createElement("div");
      sourceLine.className = "source-line";
      sourceLine.hidden = true;
      li.appendChild(sourceLine);

      listEl.appendChild(li);
    });
  }

  function renderAiPanel() {
    els.aiTableWrap.innerHTML = "";
    var plays = state.puzzle.plays;
    if (!plays || !plays.length) return;

    var totalWords = state.words.length;
    var table = document.createElement("table");
    table.className = "ai-table";
    var thead = document.createElement("thead");
    thead.innerHTML = "<tr><th>Persona</th><th>Words solved</th><th>Gave up</th><th>Attempt order</th></tr>";
    table.appendChild(thead);

    var tbody = document.createElement("tbody");
    plays.forEach(function (play) {
      var tr = document.createElement("tr");

      var tdPersona = document.createElement("td");
      tdPersona.textContent = play.persona;
      tr.appendChild(tdPersona);

      var tdSolved = document.createElement("td");
      tdSolved.textContent = play.words_solved + " / " + totalWords;
      tr.appendChild(tdSolved);

      var tdGaveUp = document.createElement("td");
      tdGaveUp.textContent = play.gave_up ? "Yes" : "No";
      tr.appendChild(tdGaveUp);

      var tdAttempts = document.createElement("td");
      (play.attempts || []).forEach(function (attempt) {
        var chip = document.createElement("span");
        chip.className = "attempt-chip";
        var word = state.words.find(function (w) { return w.id === attempt.word; });
        var guess = (attempt.guess || "").toUpperCase();
        var mark;
        if (!guess) {
          chip.classList.add("blank");
          mark = "–";
        } else if (word && guess === word.answer) {
          chip.classList.add("correct");
          mark = "\u2713";
        } else {
          chip.classList.add("wrong");
          mark = "\u2717";
        }
        chip.textContent = attempt.word + " " + mark;
        tdAttempts.appendChild(chip);
      });
      tr.appendChild(tdAttempts);

      tbody.appendChild(tr);
    });
    table.appendChild(tbody);
    els.aiTableWrap.appendChild(table);
  }

  // ---------- Selection ----------

  function selectWord(word) {
    state.selected = { wordId: word.id, direction: word.direction, cellIndex: 0 };
    focusSelected();
    highlightSelection();
  }

  function currentWord() {
    if (!state.selected) return null;
    return state.words.find(function (w) { return w.id === state.selected.wordId; });
  }

  function focusSelected() {
    var w = currentWord();
    if (!w) return;
    var cell = w.cells[state.selected.cellIndex];
    var input = state.inputs[cell[0]][cell[1]];
    if (input) {
      input.focus();
      input.select();
    }
  }

  function highlightSelection() {
    for (var r = 0; r < state.rows; r++) {
      for (var c = 0; c < state.cols; c++) {
        var cellDiv = state.inputs[r][c] ? state.inputs[r][c].parentElement : null;
        if (cellDiv) {
          cellDiv.classList.remove("in-word", "active");
        }
      }
    }
    var w = currentWord();
    var activeCell = null;
    if (w) {
      w.cells.forEach(function (cell, idx) {
        var input = state.inputs[cell[0]][cell[1]];
        if (input) {
          input.parentElement.classList.add("in-word");
          if (idx === state.selected.cellIndex) {
            activeCell = cell;
          }
        }
      });
    }
    if (activeCell) {
      state.inputs[activeCell[0]][activeCell[1]].parentElement.classList.add("active");
    }

    document.querySelectorAll(".clue-list li").forEach(function (li) {
      li.classList.toggle("selected", w && li.dataset.id === w.id);
    });

    els.activeClue.textContent = w ? (w.number + " " + w.direction.toUpperCase() + ": " + w.clue) : "";
  }

  function onCellClick(e) {
    var r = Number(e.target.dataset.r);
    var c = Number(e.target.dataset.c);
    var membership = state.cellWords[r][c];
    var w = currentWord();
    var isSameCell = w && w.cells[state.selected.cellIndex] &&
      w.cells[state.selected.cellIndex][0] === r &&
      w.cells[state.selected.cellIndex][1] === c;

    if (isSameCell && membership.across && membership.down) {
      var otherDir = state.selected.direction === "across" ? "down" : "across";
      var otherWord = membership[otherDir];
      selectWordAtCell(otherWord, r, c);
      return;
    }

    var preferDir = (w && membership[w.direction]) ? w.direction : (membership.across ? "across" : "down");
    var target = membership[preferDir];
    selectWordAtCell(target, r, c);
  }

  function selectWordAtCell(word, r, c) {
    var idx = word.cells.findIndex(function (cell) { return cell[0] === r && cell[1] === c; });
    state.selected = { wordId: word.id, direction: word.direction, cellIndex: idx === -1 ? 0 : idx };
    highlightSelection();
  }

  function onCellInput(e) {
    var r = Number(e.target.dataset.r);
    var c = Number(e.target.dataset.c);
    var value = e.target.value.toUpperCase().replace(/[^A-Z]/g, "");
    var letter = value ? value[value.length - 1] : "";
    e.target.value = letter;
    state.userGrid[r][c] = letter;
    state.inputs[r][c].parentElement.classList.remove("incorrect");

    if (letter) {
      var w = currentWord();
      if (w && state.selected.cellIndex < w.cells.length - 1) {
        state.selected.cellIndex++;
        focusSelected();
        highlightSelection();
      }
    }
  }

  function onCellKeydown(e) {
    var r = Number(e.target.dataset.r);
    var c = Number(e.target.dataset.c);

    if (e.key === "Backspace") {
      e.preventDefault();
      if (state.userGrid[r][c]) {
        state.userGrid[r][c] = "";
        e.target.value = "";
      } else {
        var w = currentWord();
        if (w && state.selected.cellIndex > 0) {
          state.selected.cellIndex--;
          var prevCell = w.cells[state.selected.cellIndex];
          state.userGrid[prevCell[0]][prevCell[1]] = "";
          focusSelected();
          highlightSelection();
          var prevInput = state.inputs[prevCell[0]][prevCell[1]];
          if (prevInput) prevInput.value = "";
        }
      }
      return;
    }

    if (e.key === "ArrowLeft" || e.key === "ArrowRight" || e.key === "ArrowUp" || e.key === "ArrowDown") {
      e.preventDefault();
      var dr = e.key === "ArrowUp" ? -1 : (e.key === "ArrowDown" ? 1 : 0);
      var dc = e.key === "ArrowLeft" ? -1 : (e.key === "ArrowRight" ? 1 : 0);
      var dir = (dr !== 0) ? "down" : "across";
      moveTo(r + dr, c + dc, dir);
      return;
    }

    if (e.key === "Tab") {
      e.preventDefault();
      goToAdjacentClue(e.shiftKey ? -1 : 1);
      return;
    }
  }

  function moveTo(r, c, dir) {
    if (r < 0 || r >= state.rows || c < 0 || c >= state.cols) return;
    if (state.blocked[r][c]) return;
    var membership = state.cellWords[r][c];
    var word = membership[dir] || membership.across || membership.down;
    if (!word) return;
    selectWordAtCell(word, r, c);
    focusSelected();
  }

  function goToAdjacentClue(delta) {
    var combined = state.across.concat(state.down);
    var w = currentWord();
    var idx = combined.findIndex(function (cw) { return cw.id === w.id; });
    var nextIdx = (idx + delta + combined.length) % combined.length;
    selectWord(combined[nextIdx]);
  }

  // ---------- Checking / revealing ----------

  function wordUserString(word) {
    return word.cells.map(function (cell) { return state.userGrid[cell[0]][cell[1]] || ""; }).join("");
  }

  function flashIncorrect(word) {
    word.cells.forEach(function (cell) {
      var input = state.inputs[cell[0]][cell[1]];
      if (input) input.parentElement.classList.add("incorrect");
    });
    setTimeout(function () {
      word.cells.forEach(function (cell) {
        var input = state.inputs[cell[0]][cell[1]];
        if (input) input.parentElement.classList.remove("incorrect");
      });
    }, 700);
  }

  function markSolved(word, revealed) {
    state.solvedIds.add(word.id);
    if (revealed) state.revealedIds.add(word.id);
    applySolvedStyling();
    showSource(word);
    checkAllSolved();
  }

  function applySolvedStyling() {
    state.words.forEach(function (word) {
      var solved = state.solvedIds.has(word.id);
      word.cells.forEach(function (cell) {
        var input = state.inputs[cell[0]] && state.inputs[cell[0]][cell[1]];
        if (input) input.parentElement.classList.toggle("solved", solved);
      });
      var li = document.querySelector('.clue-list li[data-id="' + word.id + '"]');
      if (li) li.classList.toggle("solved", solved);
    });
  }

  function isSafeHttpUrl(url) {
    if (typeof url !== "string") return false;
    try {
      var parsed = new URL(url, window.location.href);
      return parsed.protocol === "http:" || parsed.protocol === "https:";
    } catch (e) {
      return false;
    }
  }

  function showSource(word) {
    var li = document.querySelector('.clue-list li[data-id="' + word.id + '"]');
    if (!li || !word.source) return;
    var sourceLine = li.querySelector(".source-line");
    sourceLine.innerHTML = "";
    sourceLine.appendChild(document.createTextNode("Source: "));
    if (isSafeHttpUrl(word.source.url)) {
      var a = document.createElement("a");
      a.href = word.source.url;
      a.target = "_blank";
      a.rel = "noopener noreferrer";
      a.textContent = word.source.title;
      sourceLine.appendChild(a);
    } else {
      sourceLine.appendChild(document.createTextNode(word.source.title));
    }
    sourceLine.hidden = false;
  }

  function checkAllSolved() {
    if (state.solvedIds.size === state.words.length) {
      stopTimer();
      var elapsed = Date.now() - state.startTime;
      els.solvedBanner.textContent = "Solved in " + formatTime(elapsed) + "!";
      els.solvedBanner.hidden = false;
    }
  }

  els.btnCheckWord.addEventListener("click", function () {
    var w = currentWord();
    if (!w) return;
    if (wordUserString(w) === w.answer) {
      markSolved(w, false);
    } else {
      flashIncorrect(w);
    }
  });

  els.btnRevealWord.addEventListener("click", function () {
    var w = currentWord();
    if (!w) return;
    w.cells.forEach(function (cell, idx) {
      var letter = w.answer[idx];
      state.userGrid[cell[0]][cell[1]] = letter;
      var input = state.inputs[cell[0]][cell[1]];
      if (input) input.value = letter;
    });
    markSolved(w, true);
  });

  els.btnCheckPuzzle.addEventListener("click", function () {
    state.words.forEach(function (w) {
      if (state.solvedIds.has(w.id)) return;
      if (wordUserString(w) === w.answer) {
        state.solvedIds.add(w.id);
      }
    });
    applySolvedStyling();
    state.words.forEach(function (w) {
      if (state.solvedIds.has(w.id)) showSource(w);
    });
    checkAllSolved();
  });

  els.btnClear.addEventListener("click", function () {
    if (!window.confirm("Clear the whole puzzle and restart the timer?")) return;
    for (var r = 0; r < state.rows; r++) {
      for (var c = 0; c < state.cols; c++) {
        state.userGrid[r][c] = "";
        if (state.inputs[r][c]) state.inputs[r][c].value = "";
      }
    }
    state.solvedIds = new Set();
    state.revealedIds = new Set();
    document.querySelectorAll(".source-line").forEach(function (el) {
      el.hidden = true;
      el.innerHTML = "";
    });
    applySolvedStyling();
    els.solvedBanner.hidden = true;
    startTimer();
    var firstWord = state.across[0] || state.down[0];
    if (firstWord) selectWord(firstWord);
  });

  loadIndex();
})();
