(function () {
    'use strict';

    var csrfMeta = document.querySelector('meta[name="csrf-token"]');
    var csrfToken = csrfMeta ? csrfMeta.getAttribute('content') : '';
    var reactionMeta = document.querySelector('meta[name="kz-api-reaction"]');
    var commentsMeta = document.querySelector('meta[name="kz-api-comments"]');
    var commentEditMeta = document.querySelector('meta[name="kz-api-comment-edit"]');
    var staticMeta = document.querySelector('meta[name="app-static"]');
    var viewerMeta = document.querySelector('meta[name="kz-viewer-id"]');
    var viewerId = viewerMeta ? parseInt(viewerMeta.content, 10) : null;
    var reactionUrl = reactionMeta ? reactionMeta.content : '/kaizen/api/reaction';

    function commentsUrl(id) {
        var tpl = commentsMeta ? commentsMeta.content : '/kaizen/api/0/comments';
        return tpl.replace('/0/', '/' + id + '/');
    }

    function commentEditUrl(commentId) {
        var tpl = commentEditMeta ? commentEditMeta.content : '/kaizen/api/comments/0';
        return tpl.replace('/0', '/' + commentId);
    }

    function staticUrl(path) {
        if (!path) return '';
        if (path.indexOf('http') === 0 || path.indexOf('/static/') === 0) return path;
        var base = staticMeta ? staticMeta.content : '/static/';
        return base + path.replace(/^\/+/, '');
    }

    function parseJsonResponse(r) {
        if (!r.ok) {
            return r.json().catch(function () {
                throw new Error('HTTP ' + r.status);
            }).then(function (data) {
                throw new Error((data && data.message) || ('HTTP ' + r.status));
            });
        }
        return r.json();
    }

    var postingComment = false;
    var savingCommentEdit = false;

    function showMsg(title, text, icon) {
        if (window.KzDialog) {
            window.KzDialog.fire({
                icon: icon || 'warning',
                title: title,
                text: text || '',
                confirmButtonText: 'ตกลง'
            });
        }
    }

    function escapeHtml(str) {
        if (!str) return '';
        return String(str)
            .replace(/&/g, '&amp;')
            .replace(/</g, '&lt;')
            .replace(/>/g, '&gt;')
            .replace(/"/g, '&quot;');
    }

    function avatarHtml(user) {
        var name = (user && user.name) ? user.name : '—';
        var initial = escapeHtml(name.charAt(0).toUpperCase());
        if (user && user.profile_picture) {
            return '<img src="' + escapeHtml(staticUrl(user.profile_picture)) +
                '" alt="" class="kz-comment-avatar" data-initial="' + initial + '">';
        }
        return '<span class="kz-comment-avatar fallback">' + initial + '</span>';
    }

    function commentBodyHtml(c) {
        var editedTag = c.edited ? '<span class="kz-comment-edited">แก้ไขแล้ว</span>' : '';
        var timeLabel = c.edited && c.updated_at ? c.updated_at : c.created_at;
        var editBtn = c.is_mine
            ? '<button type="button" class="kz-comment-edit-btn" data-id="' + c.id + '" aria-label="แก้ไขความคิดเห็น"><i class="fas fa-pen"></i></button>'
            : '';
        var deleteBtn = c.can_delete
            ? '<button type="button" class="kz-comment-delete-btn" data-id="' + c.id + '" aria-label="ลบความคิดเห็น"><i class="fas fa-trash-alt"></i></button>'
            : '';
        return '<div class="kz-comment-header">' +
            '<div class="kz-comment-who">' +
            '<strong>' + escapeHtml(c.user.name) + '</strong>' + editedTag +
            '</div>' +
            '<div class="kz-comment-actions">' +
            '<time>' + escapeHtml(timeLabel) + '</time>' +
            editBtn +
            deleteBtn +
            '</div></div>' +
            '<p class="kz-comment-text">' + escapeHtml(c.body) + '</p>';
    }

    function renderComment(c) {
        var mine = c.is_mine || (viewerId && c.user && c.user.id === viewerId);
        return '<article class="kz-comment-item' + (mine ? ' is-mine' : '') + '" data-id="' + c.id + '">' +
            avatarHtml(c.user) +
            '<div class="kz-comment-bubble">' + commentBodyHtml(c) + '</div>' +
            '</article>';
    }

    function renderEditForm(body) {
        return '<form class="kz-comment-edit-form" autocomplete="off">' +
            '<textarea class="kz-comment-edit-input" maxlength="500" rows="2" required>' + escapeHtml(body) + '</textarea>' +
            '<div class="kz-comment-edit-actions">' +
            '<button type="button" class="kz-comment-cancel-btn">ยกเลิก</button>' +
            '<button type="submit" class="kz-comment-save-btn"><i class="fas fa-check"></i> บันทึก</button>' +
            '</div></form>';
    }

    function updateReactionUI(engageEl, data) {
        engageEl.dataset.userReaction = data.reaction || '';
        var likeBtn = engageEl.querySelector('.kz-react-btn.like');
        var dislikeBtn = engageEl.querySelector('.kz-react-btn.dislike');
        if (likeBtn) {
            likeBtn.classList.toggle('active', data.reaction === 'like');
            likeBtn.setAttribute('aria-pressed', data.reaction === 'like' ? 'true' : 'false');
            var likeIcon = likeBtn.querySelector('i');
            if (likeIcon) likeIcon.className = (data.reaction === 'like' ? 'fas' : 'far') + ' fa-thumbs-up';
            var likeCount = likeBtn.querySelector('[data-count="likes"]');
            if (likeCount) likeCount.textContent = data.likes;
        }
        if (dislikeBtn) {
            dislikeBtn.classList.toggle('active', data.reaction === 'dislike');
            dislikeBtn.setAttribute('aria-pressed', data.reaction === 'dislike' ? 'true' : 'false');
            var dislikeIcon = dislikeBtn.querySelector('i');
            if (dislikeIcon) dislikeIcon.className = (data.reaction === 'dislike' ? 'fas' : 'far') + ' fa-thumbs-down';
            var dislikeCount = dislikeBtn.querySelector('[data-count="dislikes"]');
            if (dislikeCount) dislikeCount.textContent = data.dislikes;
        }
    }

    function updateCommentCount(engageEl, count) {
        // อัปเดตทุกจุดที่แสดงจำนวนของงานเดียวกัน (การ์ดในกริด + drawer)
        var id = engageEl.dataset.submissionId;
        var targets = id
            ? Array.prototype.slice.call(document.querySelectorAll('.kz-work-engage[data-submission-id="' + id + '"]'))
            : [engageEl];
        if (targets.indexOf(engageEl) === -1) targets.push(engageEl);
        targets.forEach(function (el) {
            var countEl = el.querySelector('[data-count="comments"]');
            if (countEl) countEl.textContent = count;
            var panelCount = el.querySelector('.kz-comment-panel-count');
            if (panelCount) {
                panelCount.textContent = count;
                panelCount.dataset.panelCount = count;
            }
        });
    }

    // ── Comment drawer (การ์ดแบบ compact ในแกลเลอรี) ──
    var drawer = document.getElementById('kzCommentDrawer');
    var drawerEngage = drawer ? drawer.querySelector('.kz-comment-drawer-engage') : null;
    var drawerSourceEngage = null;
    var drawerHideTimer = null;

    function openDrawer(sourceEngage) {
        if (!drawer || !drawerEngage) return;
        var id = sourceEngage.dataset.submissionId;
        var card = sourceEngage.closest('.kz-work-card');
        var titleEl = card ? card.querySelector('.kz-work-title') : null;
        var codeEl = card ? card.querySelector('.kz-feed-code') : null;
        var authorEl = card ? card.querySelector('.kz-work-author span') : null;
        var linkEl = card ? card.querySelector('.kz-work-card-link') : null;
        var countEl = sourceEngage.querySelector('[data-count="comments"]');

        if (drawerSourceEngage && drawerSourceEngage !== sourceEngage) {
            setCommentToggleOpen(drawerSourceEngage, false);
        }
        drawerSourceEngage = sourceEngage;
        drawerEngage.dataset.submissionId = id;

        var t = drawer.querySelector('.kz-comment-drawer-title');
        if (t) t.textContent = titleEl ? titleEl.textContent.trim() : '';
        var c = drawer.querySelector('[data-drawer-code]');
        if (c) c.textContent = codeEl ? codeEl.textContent.trim() : '';
        var a = drawer.querySelector('[data-drawer-author]');
        if (a) a.textContent = authorEl ? authorEl.textContent.trim() : '';
        var l = drawer.querySelector('[data-drawer-link]');
        if (l) {
            if (linkEl && linkEl.getAttribute('href')) {
                l.href = linkEl.getAttribute('href');
                l.hidden = false;
            } else {
                l.hidden = true;
            }
        }
        var pc = drawer.querySelector('.kz-comment-panel-count');
        if (pc) pc.textContent = countEl ? countEl.textContent.trim() : '0';

        var list = drawerEngage.querySelector('.kz-comment-list');
        if (list) delete list.dataset.loaded;
        var input = drawerEngage.querySelector('.kz-comment-input');
        if (input) input.value = '';

        clearTimeout(drawerHideTimer);
        drawer.hidden = false;
        document.body.classList.add('kz-drawer-open');
        // ให้ browser วาด state เริ่มต้นก่อน แล้วค่อยเลื่อนเข้า
        requestAnimationFrame(function () { drawer.classList.add('is-open'); });
        setCommentToggleOpen(sourceEngage, true);
        loadComments(drawerEngage, true);
        if (input && window.matchMedia('(min-width: 641px)').matches) {
            setTimeout(function () { input.focus(); }, 220);
        }
    }

    function closeDrawer() {
        if (!drawer || drawer.hidden) return;
        drawer.classList.remove('is-open');
        document.body.classList.remove('kz-drawer-open');
        if (drawerSourceEngage) {
            setCommentToggleOpen(drawerSourceEngage, false);
            var toggle = drawerSourceEngage.querySelector('.kz-react-btn.comment-toggle');
            if (toggle) toggle.focus({ preventScroll: true });
        }
        drawerSourceEngage = null;
        clearTimeout(drawerHideTimer);
        drawerHideTimer = setTimeout(function () {
            drawer.hidden = true;
            if (drawerEngage) drawerEngage.dataset.submissionId = '';
        }, 260);
    }

    if (drawer) {
        drawer.addEventListener('click', function (e) {
            if (e.target.closest('[data-drawer-close]')) {
                e.preventDefault();
                closeDrawer();
            }
        });
        document.addEventListener('keydown', function (e) {
            if (e.key === 'Escape' && !drawer.hidden) closeDrawer();
        });
    }

    function setCommentToggleOpen(engageEl, open) {
        var toggle = engageEl.querySelector('.kz-react-btn.comment-toggle');
        if (toggle) {
            toggle.classList.toggle('is-open', open);
            toggle.setAttribute('aria-expanded', open ? 'true' : 'false');
        }
    }

    function postReaction(engageEl, reaction) {
        var id = engageEl.dataset.submissionId;
        var likeBtn = engageEl.querySelector('.kz-react-btn.like');
        var dislikeBtn = engageEl.querySelector('.kz-react-btn.dislike');
        if (likeBtn) likeBtn.disabled = true;
        if (dislikeBtn) dislikeBtn.disabled = true;

        fetch(reactionUrl, {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json',
                'X-CSRFToken': csrfToken
            },
            body: JSON.stringify({ submission_id: parseInt(id, 10), reaction: reaction })
        })
        .then(parseJsonResponse)
        .then(function (data) {
            if (!data.success) {
                showMsg('ไม่สำเร็จ', data.message || 'เกิดข้อผิดพลาด', 'error');
                return;
            }
            updateReactionUI(engageEl, data);
        })
        .catch(function () { showMsg('เชื่อมต่อไม่ได้', 'ไม่สามารถเชื่อมต่อเซิร์ฟเวอร์ได้', 'error'); })
        .finally(function () {
            if (likeBtn) likeBtn.disabled = false;
            if (dislikeBtn) dislikeBtn.disabled = false;
        });
    }

    function renderCommentList(list, comments) {
        if (!comments.length) {
            list.innerHTML = '<div class="kz-comment-empty"><i class="far fa-comment-dots"></i><span>ยังไม่มีความคิดเห็น<br>เป็นคนแรกที่แสดงความคิดเห็น</span></div>';
            return;
        }
        list.innerHTML = comments.map(renderComment).join('');
    }

    function loadComments(engageEl, force) {
        var id = engageEl.dataset.submissionId;
        var list = engageEl.querySelector('.kz-comment-list');
        if (!list) return Promise.resolve();
        if (list.dataset.loaded === '1' && !force) return Promise.resolve();

        list.innerHTML = '<div class="kz-comment-loading"><i class="fas fa-spinner fa-spin"></i> กำลังโหลด...</div>';

        return fetch(commentsUrl(id))
            .then(parseJsonResponse)
            .then(function (data) {
                if (!data.success) {
                    list.innerHTML = '<p class="kz-comment-empty">' + escapeHtml(data.message || 'โหลดไม่สำเร็จ') + '</p>';
                    return;
                }
                list.dataset.loaded = '1';
                updateCommentCount(engageEl, data.count);
                renderCommentList(list, data.comments);
            })
            .catch(function () {
                list.innerHTML = '<p class="kz-comment-empty">ไม่สามารถโหลดความคิดเห็นได้</p>';
            });
    }

    function postComment(engageEl, body) {
        if (postingComment) return Promise.resolve();
        postingComment = true;
        var id = engageEl.dataset.submissionId;
        var list = engageEl.querySelector('.kz-comment-list');
        var input = engageEl.querySelector('.kz-comment-input');
        var sendBtn = engageEl.querySelector('.kz-comment-send');
        if (sendBtn) sendBtn.disabled = true;

        return fetch(commentsUrl(id), {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json',
                'X-CSRFToken': csrfToken
            },
            body: JSON.stringify({ body: body })
        })
        .then(parseJsonResponse)
        .then(function (data) {
            if (!data.success) {
                showMsg('ไม่สำเร็จ', data.message || 'เกิดข้อผิดพลาด', 'error');
                return;
            }
            if (list) {
                var empty = list.querySelector('.kz-comment-empty');
                if (empty) empty.remove();
                list.insertAdjacentHTML('beforeend', renderComment(data.comment));
                list.dataset.loaded = '1';
                list.scrollTop = list.scrollHeight;
            }
            updateCommentCount(engageEl, data.count);
            if (input) input.value = '';
        })
        .catch(function () { showMsg('เชื่อมต่อไม่ได้', 'ไม่สามารถเชื่อมต่อเซิร์ฟเวอร์ได้', 'error'); })
        .finally(function () {
            postingComment = false;
            if (sendBtn) sendBtn.disabled = false;
        });
    }

    function startEdit(commentEl) {
        if (commentEl.classList.contains('is-editing')) return;
        var textEl = commentEl.querySelector('.kz-comment-text');
        if (!textEl) return;
        var body = textEl.textContent;
        commentEl.classList.add('is-editing');
        var bubble = commentEl.querySelector('.kz-comment-bubble');
        bubble.dataset.originalHtml = bubble.innerHTML;
        bubble.innerHTML = renderEditForm(body);
        var textarea = bubble.querySelector('.kz-comment-edit-input');
        if (textarea) {
            textarea.focus();
            textarea.setSelectionRange(textarea.value.length, textarea.value.length);
        }
    }

    function cancelEdit(commentEl) {
        var bubble = commentEl.querySelector('.kz-comment-bubble');
        if (bubble && bubble.dataset.originalHtml) {
            bubble.innerHTML = bubble.dataset.originalHtml;
            delete bubble.dataset.originalHtml;
        }
        commentEl.classList.remove('is-editing');
    }

    function saveEdit(commentEl, engageEl) {
        if (savingCommentEdit) return;
        var bubble = commentEl.querySelector('.kz-comment-bubble');
        var textarea = bubble.querySelector('.kz-comment-edit-input');
        var saveBtn = bubble.querySelector('.kz-comment-save-btn');
        var body = textarea ? textarea.value.trim() : '';
        if (!body) {
            showMsg('กรุณาพิมพ์ความคิดเห็น', 'ความคิดเห็นต้องไม่ว่างเปล่า', 'warning');
            return;
        }

        savingCommentEdit = true;
        if (saveBtn) saveBtn.disabled = true;
        var commentId = commentEl.dataset.id;

        fetch(commentEditUrl(commentId), {
            method: 'PUT',
            headers: {
                'Content-Type': 'application/json',
                'X-CSRFToken': csrfToken
            },
            body: JSON.stringify({ body: body })
        })
        .then(parseJsonResponse)
        .then(function (data) {
            if (!data.success) {
                showMsg('ไม่สำเร็จ', data.message || 'เกิดข้อผิดพลาด', 'error');
                return;
            }
            commentEl.classList.remove('is-editing');
            commentEl.classList.add('is-mine');
            bubble.innerHTML = commentBodyHtml(data.comment);
            delete bubble.dataset.originalHtml;
        })
        .catch(function () { showMsg('เชื่อมต่อไม่ได้', 'ไม่สามารถเชื่อมต่อเซิร์ฟเวอร์ได้', 'error'); })
        .finally(function () {
            savingCommentEdit = false;
            if (saveBtn) saveBtn.disabled = false;
        });
    }

    var deletingComment = false;

    function confirmDeleteComment(commentEl, engageEl) {
        if (deletingComment || !commentEl) return;

        function runDelete() {
            deletingComment = true;
            var commentId = commentEl.dataset.id;
            var deleteBtn = commentEl.querySelector('.kz-comment-delete-btn');
            if (deleteBtn) deleteBtn.disabled = true;

            fetch(commentEditUrl(commentId), {
                method: 'DELETE',
                headers: { 'X-CSRFToken': csrfToken }
            })
            .then(parseJsonResponse)
            .then(function (data) {
                if (!data.success) {
                    showMsg('ไม่สำเร็จ', data.message || 'เกิดข้อผิดพลาด', 'error');
                    return;
                }
                commentEl.remove();
                if (engageEl) {
                    updateCommentCount(engageEl, data.count);
                    var list = engageEl.querySelector('.kz-comment-list');
                    if (list && !list.querySelector('.kz-comment-item')) {
                        renderCommentList(list, []);
                    }
                }
            })
            .catch(function () { showMsg('เชื่อมต่อไม่ได้', 'ไม่สามารถเชื่อมต่อเซิร์ฟเวอร์ได้', 'error'); })
            .finally(function () {
                deletingComment = false;
                if (deleteBtn) deleteBtn.disabled = false;
            });
        }

        if (window.KzDialog) {
            window.KzDialog.fire({
                icon: 'warning',
                title: 'ลบความคิดเห็น?',
                text: 'ความคิดเห็นนี้จะถูกลบถาวร',
                showCancelButton: true,
                confirmButtonText: 'ลบ',
                cancelButtonText: 'ยกเลิก',
                confirmButtonColor: '#ef4444'
            }).then(function (result) {
                if (result.isConfirmed) runDelete();
            });
        } else if (window.confirm('ลบความคิดเห็นนี้?')) {
            runDelete();
        }
    }

    document.addEventListener('click', function (e) {
        var reactBtn = e.target.closest('.kz-react-btn[data-reaction]');
        if (reactBtn) {
            e.preventDefault();
            e.stopPropagation();
            var engageEl = reactBtn.closest('.kz-work-engage');
            if (engageEl) postReaction(engageEl, reactBtn.dataset.reaction);
            return;
        }

        var editBtn = e.target.closest('.kz-comment-edit-btn');
        if (editBtn) {
            e.preventDefault();
            e.stopPropagation();
            var commentEl = editBtn.closest('.kz-comment-item');
            if (commentEl) startEdit(commentEl);
            return;
        }

        var deleteBtn = e.target.closest('.kz-comment-delete-btn');
        if (deleteBtn) {
            e.preventDefault();
            e.stopPropagation();
            var commentElDel = deleteBtn.closest('.kz-comment-item');
            var engageDel = deleteBtn.closest('.kz-work-engage');
            if (commentElDel) confirmDeleteComment(commentElDel, engageDel);
            return;
        }

        var cancelBtn = e.target.closest('.kz-comment-cancel-btn');
        if (cancelBtn) {
            e.preventDefault();
            e.stopPropagation();
            var item = cancelBtn.closest('.kz-comment-item');
            if (item) cancelEdit(item);
            return;
        }

        var commentToggle = e.target.closest('.kz-react-btn.comment-toggle');
        if (commentToggle) {
            e.preventDefault();
            e.stopPropagation();
            var engage = commentToggle.closest('.kz-work-engage');
            if (!engage) return;
            var panel = engage.querySelector('.kz-work-comment-panel');
            if (!panel) {
                // การ์ดแบบ compact ไม่มีแผงในตัว → เปิด drawer แทน
                if (drawer && drawerSourceEngage === engage && !drawer.hidden) closeDrawer();
                else openDrawer(engage);
                return;
            }
            var isOpen = !panel.hidden;
            document.querySelectorAll('.kz-work-comment-panel:not([hidden])').forEach(function (p) {
                var parent = p.closest('.kz-work-engage');
                if (p !== panel) {
                    p.hidden = true;
                    if (parent) setCommentToggleOpen(parent, false);
                }
            });
            panel.hidden = isOpen;
            setCommentToggleOpen(engage, !isOpen);
            if (isOpen) {
                var list = engage.querySelector('.kz-comment-list');
                if (list) delete list.dataset.loaded;
            } else {
                loadComments(engage, true);
                var input = panel.querySelector('.kz-comment-input');
                if (input) setTimeout(function () { input.focus(); }, 120);
            }
            return;
        }
    });

    document.addEventListener('submit', function (e) {
        var editForm = e.target.closest('.kz-comment-edit-form');
        if (editForm) {
            e.preventDefault();
            e.stopPropagation();
            var commentEl = editForm.closest('.kz-comment-item');
            var engageEl = commentEl ? commentEl.closest('.kz-work-engage') : null;
            if (commentEl) saveEdit(commentEl, engageEl);
            return;
        }

        var form = e.target.closest('.kz-comment-form');
        if (!form) return;
        e.preventDefault();
        e.stopPropagation();
        var engageEl = form.closest('.kz-work-engage');
        var input = form.querySelector('.kz-comment-input');
        var body = input ? input.value.trim() : '';
        if (!body || !engageEl) return;
        postComment(engageEl, body);
    });

    // 'error' does not bubble, so listen in the capture phase.
    document.addEventListener('error', function (e) {
        var img = e.target;
        if (!img || img.tagName !== 'IMG') return;
        if (!img.classList.contains('kz-comment-avatar')) return;
        var span = document.createElement('span');
        span.className = 'kz-comment-avatar fallback';
        span.textContent = img.getAttribute('data-initial') || '';
        if (img.parentNode) img.parentNode.replaceChild(span, img);
    }, true);

    window.KaizenEngagement = { loadComments: loadComments };
})();
