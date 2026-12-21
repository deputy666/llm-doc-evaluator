/* ============================================================
   前端交互脚本：标签切换、拖拽上传、字符计数、大模型配置开关
   ============================================================ */
(function () {
  'use strict';

  // ---------- 标签页切换 ----------
  const tabs = document.querySelectorAll('.tab');
  const panes = document.querySelectorAll('.pane');
  const inputMode = document.getElementById('inputMode');

  tabs.forEach(function (tab) {
    tab.addEventListener('click', function () {
      tabs.forEach(function (t) { t.classList.remove('active'); });
      panes.forEach(function (p) { p.classList.remove('active'); });
      tab.classList.add('active');
      const target = document.getElementById(tab.dataset.target);
      if (target) target.classList.add('active');
      if (inputMode) inputMode.value = (tab.dataset.target === 'textPane') ? 'text' : 'upload';
    });
  });

  // ---------- 文件选择显示 ----------
  const fileInput = document.getElementById('fileInput');
  const fileInfo = document.getElementById('fileInfo');
  const dropzone = document.getElementById('dropzone');

  function showFileName(file) {
    if (!file) return;
    if (fileInfo) {
      fileInfo.hidden = false;
      fileInfo.textContent = '✅ 已选择：' + file.name + '（' + (file.size / 1024).toFixed(1) + ' KB）';
    }
  }

  if (fileInput) {
    fileInput.addEventListener('change', function () {
      showFileName(fileInput.files[0]);
    });
  }

  // ---------- 拖拽上传 ----------
  if (dropzone) {
    ['dragenter', 'dragover'].forEach(function (evt) {
      dropzone.addEventListener(evt, function (e) {
        e.preventDefault();
        dropzone.classList.add('dragover');
      });
    });
    ['dragleave', 'drop'].forEach(function (evt) {
      dropzone.addEventListener(evt, function (e) {
        e.preventDefault();
        dropzone.classList.remove('dragover');
      });
    });
    dropzone.addEventListener('drop', function (e) {
      const file = e.dataTransfer.files[0];
      if (file && fileInput) {
        fileInput.files = e.dataTransfer.files;
        showFileName(file);
      }
    });
  }

  // ---------- 字符计数 ----------
  const textArea = document.getElementById('textContent');
  const charCount = document.getElementById('charCount');
  if (textArea && charCount) {
    textArea.addEventListener('input', function () {
      charCount.textContent = textArea.value.length;
    });
  }

  // ---------- 大模型配置开关 ----------
  const llmEnabled = document.getElementById('llmEnabled');
  const llmFields = document.getElementById('llmFields');
  if (llmEnabled && llmFields) {
    llmEnabled.addEventListener('change', function () {
      llmFields.hidden = !llmEnabled.checked;
    });
  }

  // ---------- 提交前校验 ----------
  const form = document.getElementById('evalForm');
  if (form) {
    form.addEventListener('submit', function (e) {
      const mode = inputMode ? inputMode.value : 'upload';
      if (mode === 'text') {
        const text = textArea ? textArea.value.trim() : '';
        if (text.length < 20) {
          e.preventDefault();
          alert('请输入至少 20 个字符的文本内容。');
        }
      } else {
        if (fileInput && !fileInput.files.length) {
          e.preventDefault();
          alert('请先选择要评估的文件。');
          if (dropzone) dropzone.scrollIntoView({ behavior: 'smooth', block: 'center' });
        }
      }
    });
  }
})();
